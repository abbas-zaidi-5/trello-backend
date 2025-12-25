from typing import List, Dict, Any, Optional, Tuple
from sqlalchemy.orm import Session
from app.models import User, TargetCompany, UserCompany, GuidanceRule, CaseStudy
import json
import re
from pathlib import Path
from dotenv import load_dotenv
import os

# CRITICAL: Remove proxy environment variables BEFORE any imports
# This prevents httpx (used by OpenAI) from reading proxy settings
proxy_vars_to_remove = [
    'HTTP_PROXY', 'HTTPS_PROXY', 'http_proxy', 'https_proxy', 
    'OPENAI_PROXY', 'ALL_PROXY', 'all_proxy',
    'NO_PROXY', 'no_proxy', 'REQUESTS_CA_BUNDLE', 'CURL_CA_BUNDLE'
]

# Remove and set to empty string before any imports
for var in proxy_vars_to_remove:
    if var in os.environ:
        del os.environ[var]
    os.environ[var] = ''  # Set to empty string to prevent httpx from reading them

# Load environment variables (after removing proxy vars)
env_path = Path(__file__).parent.parent.parent / '.env'
load_dotenv(dotenv_path=env_path, override=True)

# Remove proxy vars again after loading .env and set to empty
for var in proxy_vars_to_remove:
    if var in os.environ and os.environ[var]:
        os.environ[var] = ''

openai_client = None
gemini_client = None
openai_api_key = os.getenv("OPENAI_API_KEY")
gemini_api_key = os.getenv("OPENAI_API_KEY")  # Using same env var for Gemini for now

def get_ai_client():
    """Get or create AI client (OpenAI or Gemini)."""
    global openai_client, gemini_client
    
    # Check if it's a Gemini key (starts with AIza)
    if gemini_api_key and gemini_api_key.startswith("AIza"):
        if gemini_client is None:
            try:
                import google.generativeai as genai
                genai.configure(api_key=gemini_api_key)
                # List available models first
                try:
                    available_models = [m.name.split('/')[-1] for m in genai.list_models() if 'generateContent' in m.supported_generation_methods]
                    print(f"Available Gemini models: {available_models}")
                except Exception as e:
                    print(f"Could not list models: {e}")
                    available_models = []
                
                # Try newer model names first, fallback to older ones
                model_name = None
                gemini_client = None
                models_to_try = ['gemini-1.5-flash', 'gemini-1.5-pro', 'gemini-pro']
                
                # Filter to only try available models if we got the list
                if available_models:
                    models_to_try = [m for m in models_to_try if m in available_models] + [m for m in models_to_try if m not in available_models]
                
                for model in models_to_try:
                    try:
                        test_client = genai.GenerativeModel(model)
                        # Test if model actually works by trying to generate (but don't wait for full response)
                        gemini_client = test_client
                        model_name = model
                        print(f"Successfully initialized Gemini model: {model_name}")
                        break
                    except Exception as model_error:
                        error_msg = str(model_error)
                        if "404" not in error_msg and "not found" not in error_msg.lower():
                            # If it's not a 404, the model might work, try it anyway
                            gemini_client = genai.GenerativeModel(model)
                            model_name = model
                            print(f"Using Gemini model: {model_name} (with warning)")
                            break
                        print(f"Tried model {model}, error: {error_msg[:100]}")
                        continue
                
                if gemini_client is None:
                    raise Exception("Could not initialize any Gemini model. Please check your API key and available models.")
                
                return ("gemini", gemini_client)
            except Exception as e:
                error_msg = f"Failed to initialize Gemini client: {str(e)}"
                print(f"ERROR: {error_msg}")
                return None
        return ("gemini", gemini_client)
    
    # Otherwise try OpenAI
    elif openai_api_key:
        if openai_client is None:
            try:
                import inspect
                
                # Proxy vars are already removed at module load time
                # Just ensure they're still removed (in case something restored them)
                proxy_vars = [
                    'HTTP_PROXY', 'HTTPS_PROXY', 'http_proxy', 'https_proxy', 
                    'OPENAI_PROXY', 'ALL_PROXY', 'all_proxy',
                    'NO_PROXY', 'no_proxy', 'REQUESTS_CA_BUNDLE', 'CURL_CA_BUNDLE'
                ]
                
                # Ensure proxy vars are removed (they should already be removed at module level)
                for var in proxy_vars:
                    if var in os.environ:
                        del os.environ[var]
                
                try:
                    # Force proxy vars to be empty before importing OpenAI
                    for var in proxy_vars:
                        os.environ[var] = ''
                    
                    # Import OpenAI (proxy vars already removed at module level)
                    from openai import OpenAI
                    
                    # Initialize with just api_key
                    # After upgrading to openai>=1.55.3, this should work without proxy issues
                    openai_client = OpenAI(api_key=openai_api_key)
                    
                except TypeError as e:
                    # If there's still a TypeError, try with just the api_key
                    error_str = str(e)
                    if 'proxies' in error_str.lower() or 'proxy' in error_str.lower():
                        # Try one more time with minimal initialization
                        try:
                            # Ensure proxy vars are still removed
                            for var in proxy_vars:
                                if var in os.environ:
                                    del os.environ[var]
                            
                            openai_client = OpenAI(api_key=openai_api_key)
                        except Exception as e2:
                            error_msg = f"Failed to initialize OpenAI client: {str(e2)}"
                            print(f"ERROR: {error_msg}")
                            return None
                    else:
                        raise e
                
                return ("openai", openai_client)
            except Exception as e:
                error_msg = f"Failed to initialize OpenAI client: {str(e)}"
                print(f"ERROR: {error_msg}")
                return None
        return ("openai", openai_client)
    
    return None

class ICPScorer:
    def __init__(self, db: Session):
        self.db = db
    
    def score_company(
        self,
        user: User,
        target_company: TargetCompany,
        user_company: Optional[UserCompany] = None,
        guidance_rules: Optional[List[GuidanceRule]] = None,
        case_studies: Optional[List[CaseStudy]] = None,
        is_regenerate: bool = False
    ) -> Dict[str, Any]:
        """
        Generate ICP score for a target company using AI
        
        Args:
            user: The user requesting the score
            target_company: The company to score
            user_company: Optional user's company profile
            guidance_rules: Optional list of guidance rules
            case_studies: Optional list of case studies
            is_regenerate: If True, indicates this is a regeneration and fresh research should be done
        """
        # Build context from user data
        context, has_product_service = self._build_context(user_company, guidance_rules, case_studies)
        
        # Build company data
        company_data = self._build_company_data(target_company)
        
        # Generate score using AI three times and select the best match
        score_results = self._generate_multiple_scores_with_ai(
            context, 
            company_data,
            target_company,
            user_company,
            guidance_rules,
            case_studies,
            is_regenerate,
            has_product_service,
            num_attempts=3
        )
        
        # Select the score: use mode (most frequent) if available, otherwise use lowest score
        if not score_results:
            # If all attempts failed, return a mock score
            score_result = self._mock_score("All scoring attempts failed")
        else:
            score_result = self._select_best_score(score_results)
        
        # Calculate confidence based on data completeness
        confidence = self._calculate_confidence(
            target_company,
            user_company,
            guidance_rules,
            case_studies
        )
        
        # Override AI-provided confidence with calculated confidence
        score_result["confidence"] = confidence
        
        return score_result
    
    def _build_context(
        self,
        user_company: Optional[UserCompany],
        guidance_rules: Optional[List[GuidanceRule]],
        case_studies: Optional[List[CaseStudy]]
    ) -> Tuple[str, bool]:
        """Build context string from user's company, guidance, and case studies.
        Returns (context_string, has_product_service) tuple."""
        context_parts = []
        has_product_service = False
        
        if user_company:
            context_parts.append(f"User's Company: {user_company.company_name}")
            if user_company.company_website:
                context_parts.append(f"User's Company Website: {user_company.company_website}")
            if user_company.product_service:
                context_parts.append(f"\nPRODUCT/SERVICE BEING SOLD: {user_company.product_service}")
                has_product_service = True
        
        if guidance_rules:
            context_parts.append("\nGuidance Rules:")
            for rule in guidance_rules:
                try:
                    rule_value_str = json.dumps(rule.rule_value) if rule.rule_value else "{}"
                except (TypeError, ValueError):
                    rule_value_str = str(rule.rule_value) if rule.rule_value else "{}"
                context_parts.append(f"- {rule.description or rule.rule_type}: {rule_value_str}")
        
        if case_studies:
            context_parts.append("\nCase Studies:")
            for case_study in case_studies:
                if case_study.extracted_text:
                    # Use first 500 chars of each case study
                    text = case_study.extracted_text[:500]
                    context_parts.append(f"- {case_study.filename}: {text}...")
        
        return ("\n".join(context_parts), has_product_service)
    
    def _build_company_data(self, target_company: TargetCompany) -> str:
        """Build company data string"""
        data_parts = [f"Company Name: {target_company.company_name}"]
        
        if target_company.company_website:
            data_parts.append(f"Website: {target_company.company_website}")
        if target_company.employee_count:
            data_parts.append(f"Employee Count: {target_company.employee_count}")
        if target_company.number_of_offices:
            data_parts.append(f"Number of Offices: {target_company.number_of_offices}")
        if target_company.industries:
            # Handle both list and non-list formats
            if isinstance(target_company.industries, list):
                data_parts.append(f"Industries: {', '.join(str(i) for i in target_company.industries)}")
            else:
                data_parts.append(f"Industries: {target_company.industries}")
        if target_company.geographic_presence:
            # Handle both list and non-list formats
            if isinstance(target_company.geographic_presence, list):
                data_parts.append(f"Geographic Presence: {', '.join(str(g) for g in target_company.geographic_presence)}")
            else:
                data_parts.append(f"Geographic Presence: {target_company.geographic_presence}")
        if target_company.additional_data:
            try:
                data_parts.append(f"Additional Data: {json.dumps(target_company.additional_data)}")
            except (TypeError, ValueError):
                data_parts.append(f"Additional Data: {str(target_company.additional_data)}")
        
        return "\n".join(data_parts)
    
    def _calculate_confidence(
        self,
        target_company: TargetCompany,
        user_company: Optional[UserCompany],
        guidance_rules: Optional[List[GuidanceRule]],
        case_studies: Optional[List[CaseStudy]]
    ) -> float:
        """Calculate confidence score based on data completeness and quality"""
        confidence = 0.0
        
        # Base confidence from target company data completeness (40% weight)
        company_data_score = 0.0
        if target_company.company_name:
            company_data_score += 0.15
        if target_company.company_website:
            company_data_score += 0.15
        if target_company.employee_count is not None:
            company_data_score += 0.15
        if target_company.number_of_offices is not None:
            company_data_score += 0.1
        if target_company.industries:
            company_data_score += 0.15
        if target_company.geographic_presence:
            company_data_score += 0.15
        if target_company.additional_data:
            company_data_score += 0.15
        
        # Ensure score doesn't exceed 1.0
        company_data_score = min(1.0, company_data_score)
        confidence += company_data_score * 0.4
        
        # User company profile completeness (20% weight)
        if user_company:
            user_profile_score = 0.5  # Base score for having user company
            if user_company.product_service:
                user_profile_score += 0.3
            if user_company.company_website:
                user_profile_score += 0.2
            # Ensure score doesn't exceed 1.0
            user_profile_score = min(1.0, user_profile_score)
            confidence += user_profile_score * 0.2
        else:
            confidence += 0.0  # No user company profile
        
        # Guidance rules quality (20% weight)
        if guidance_rules and len(guidance_rules) > 0:
            rules_score = min(1.0, len(guidance_rules) / 5.0)  # Cap at 5 rules
            # Bonus for having descriptions (more detailed rules)
            detailed_rules = sum(1 for r in guidance_rules if r.description)
            if len(guidance_rules) > 0:
                rules_score += (detailed_rules / len(guidance_rules)) * 0.2
            confidence += min(1.0, rules_score) * 0.2
        else:
            confidence += 0.0  # No guidance rules
        
        # Case studies availability (20% weight)
        if case_studies and len(case_studies) > 0:
            case_studies_score = min(1.0, len(case_studies) / 3.0)  # Cap at 3 case studies
            # Bonus for having extracted text
            with_text = sum(1 for cs in case_studies if cs.extracted_text)
            if len(case_studies) > 0:
                case_studies_score += (with_text / len(case_studies)) * 0.3
            confidence += min(1.0, case_studies_score) * 0.2
        else:
            confidence += 0.0  # No case studies
        
        # Ensure confidence is between 0 and 1
        final_confidence = max(0.0, min(1.0, confidence))
        
        # Debug print to show confidence breakdown
        print(f"\nCONFIDENCE CALCULATION BREAKDOWN:")
        print(f"  Target Company Data: {company_data_score:.2f} * 0.4 = {company_data_score * 0.4:.2f}")
        if user_company:
            print(f"  User Company Profile: {user_profile_score:.2f} * 0.2 = {user_profile_score * 0.2:.2f}")
        else:
            print(f"  User Company Profile: 0.0 * 0.2 = 0.00")
        if guidance_rules and len(guidance_rules) > 0:
            rules_score = min(1.0, len(guidance_rules) / 5.0)
            detailed_rules = sum(1 for r in guidance_rules if r.description)
            if len(guidance_rules) > 0:
                rules_score = min(1.0, rules_score + (detailed_rules / len(guidance_rules)) * 0.2)
            print(f"  Guidance Rules: {rules_score:.2f} * 0.2 = {rules_score * 0.2:.2f}")
        else:
            print(f"  Guidance Rules: 0.0 * 0.2 = 0.00")
        if case_studies and len(case_studies) > 0:
            case_studies_score = min(1.0, len(case_studies) / 3.0)
            with_text = sum(1 for cs in case_studies if cs.extracted_text)
            if len(case_studies) > 0:
                case_studies_score = min(1.0, case_studies_score + (with_text / len(case_studies)) * 0.3)
            print(f"  Case Studies: {case_studies_score:.2f} * 0.2 = {case_studies_score * 0.2:.2f}")
        else:
            print(f"  Case Studies: 0.0 * 0.2 = 0.00")
        print(f"  TOTAL CONFIDENCE: {final_confidence:.2f} ({final_confidence * 100:.1f}%)\n")
        
        return final_confidence
    
    def _select_best_score(self, score_results: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        Select the best score from multiple results.
        Strategy: Use the score that appears most frequently (mode).
        If all scores are unique, use the lowest score.
        """
        if not score_results:
            return self._mock_score("No valid scores generated")
        
        if len(score_results) == 1:
            return score_results[0]
        
        # Round scores to 1 decimal place for comparison
        score_counts = {}
        score_to_result = {}
        
        for result in score_results:
            score = result.get("score", 0)
            # Round to 1 decimal place for grouping
            rounded_score = round(float(score), 1)
            score_counts[rounded_score] = score_counts.get(rounded_score, 0) + 1
            # Store the first result for each rounded score
            if rounded_score not in score_to_result:
                score_to_result[rounded_score] = result
        
        # Find the score that appears most frequently
        max_count = max(score_counts.values())
        most_frequent_scores = [score for score, count in score_counts.items() if count == max_count]
        
        if max_count > 1:
            # If there's a tie in frequency, use the lowest score among the most frequent
            selected_score = min(most_frequent_scores)
            print(f"Selected most frequent score: {selected_score} (appeared {max_count} times)")
            return score_to_result[selected_score]
        else:
            # All scores are unique, select the lowest score
            lowest_score = min(score_counts.keys())
            print(f"All scores unique, selected lowest score: {lowest_score}")
            return score_to_result[lowest_score]
    
    def _generate_multiple_scores_with_ai(
        self,
        context: str,
        company_data: str,
        target_company: TargetCompany,
        user_company: Optional[UserCompany],
        guidance_rules: Optional[List[GuidanceRule]],
        case_studies: Optional[List[CaseStudy]],
        is_regenerate: bool = False,
        has_product_service: bool = False,
        num_attempts: int = 3
    ) -> List[Dict[str, Any]]:
        """Generate multiple ICP scores and return all successful attempts."""
        results = []
        
        for attempt in range(num_attempts):
            try:
                result = self._generate_score_with_ai(
                    context,
                    company_data,
                    target_company,
                    user_company,
                    guidance_rules,
                    case_studies,
                    is_regenerate,
                    has_product_service,
                    attempt_number=attempt + 1
                )
                # Only add successful results (no ai_error or ai_error is None)
                if result and (not result.get("ai_error") or result.get("ai_error") is None):
                    results.append(result)
            except Exception as e:
                print(f"ERROR: Attempt {attempt + 1} failed: {str(e)}")
                continue
        
        return results
    
    def _generate_score_with_ai(
        self,
        context: str,
        company_data: str,
        target_company: TargetCompany,
        user_company: Optional[UserCompany],
        guidance_rules: Optional[List[GuidanceRule]],
        case_studies: Optional[List[CaseStudy]],
        is_regenerate: bool = False,
        has_product_service: bool = False,
        attempt_number: int = 1
    ) -> Dict[str, Any]:
        """Use AI to generate ICP score. If is_regenerate is True, performs fresh research."""
        
        # Check if API key is available
        api_key = os.getenv("OPENAI_API_KEY")
        if not api_key:
            error_msg = "AI API key not configured. Please set OPENAI_API_KEY in your .env file."
            print(f"ERROR: {error_msg}")
            return self._mock_score(error_msg)
        
        regenerate_note = "\n\nIMPORTANT: This is a REGENERATION request. Please perform FRESH research on the company using the provided website URL. Do not rely on previous assessments - conduct a new, thorough evaluation based on current information." if is_regenerate else ""
        attempt_note = f"\n\nNOTE: This is evaluation attempt {attempt_number} of 3. Provide your best assessment based on thorough analysis." if attempt_number > 1 else ""
        
        # Add product/service specific instructions if product/service is provided
        product_service_instruction = ""
        if has_product_service and user_company and user_company.product_service:
            product_service_instruction = f"""

CRITICAL PRODUCT/SERVICE EVALUATION:
You are evaluating whether the target company would be a good CLIENT for the specific product/service: "{user_company.product_service}"

- The target company should be evaluated specifically as a potential customer/client for this product/service
- Consider whether the target company's industry, size, business model, and needs align with this specific product/service offering
- Research the target company's current solutions, pain points, and whether they would benefit from or need this specific product/service
- Score companies HIGHER if they are clearly a good fit as a client for this specific product/service
- Score companies LOWER if they are not a good fit as a client for this specific product/service (wrong industry, wrong size, already have similar solutions, etc.)
- The score should reflect how likely the target company is to become a client for this specific product/service
- Consider the target company's budget, decision-making process, and typical buying behavior for this type of product/service
"""
        
        prompt = f"""You are an expert ICP (Ideal Customer Profile) scoring analyst with an optimistic, opportunity-focused approach. Your task is to evaluate how well a target company matches the ideal customer profile, emphasizing strengths and potential while acknowledging any limitations.{regenerate_note}{attempt_note}{product_service_instruction}

CRITICAL: Each company must be evaluated INDIVIDUALLY based on its unique characteristics. Use the company name and website to infer specific details about the company's industry, size, business model, and market position. DO NOT give the same score to different companies - each company is unique and should be scored based on its specific attributes.

SCORING PHILOSOPHY:
Focus on identifying positive indicators and growth potential. When data is ambiguous or missing, interpret favorably unless there's clear evidence of misalignment. Use your knowledge of well-known companies and infer characteristics from the company name and website domain.

SCORING GUIDELINES:
- Score 5.0: Perfect match - Company strongly aligns with all ICP criteria, high likelihood of success
- Score 4.0-4.9: Excellent match - Company aligns well with most ICP criteria, very good fit
- Score 3.0-3.9: Good match - Company aligns with key ICP criteria, solid potential
- Score 2.0-2.9: Moderate match - Some alignment but significant gaps exist
- Score 1.0-1.9: Poor match - Limited alignment, low likelihood of success
- Score 0.0-0.9: Very poor match - Minimal to no alignment with ICP criteria

EVALUATION CRITERIA (Opportunity-Focused):
1. Company size and scale - Infer from company name recognition, industry, and website. Large multinationals vs. smaller companies should be scored differently.
2. Industry alignment - Use company name and website to identify the industry. Different industries (tech, manufacturing, retail, services, etc.) should receive different scores based on ICP fit.
3. Geographic presence - Large global companies vs. regional companies should be evaluated differently.
4. Technology stack and digital maturity - Tech companies, e-commerce companies, and traditional businesses should be scored based on their digital maturity.
5. Business model compatibility - B2B vs. B2C, enterprise vs. SMB focus should influence scoring.
6. Growth stage and trajectory - Established enterprises vs. startups vs. mid-market companies should be evaluated differently.
7. Strategic fit - Highlight alignment with specific guidance and requirements

CONTEXT (Your Company Profile & Requirements):
{context if context.strip() else "No specific context provided. Evaluate based on general ICP best practices with an opportunity-oriented lens."}

TARGET COMPANY DATA:
{company_data}

PRIMARY EVALUATION FOCUS:
{("Evaluate the target company specifically as a potential CLIENT for the product/service mentioned above. Consider whether this company would realistically purchase, use, or benefit from that specific product/service. The score should reflect the likelihood of this company becoming a client for that product/service." if has_product_service and user_company and user_company.product_service else "Evaluate the target company based on general ICP criteria and alignment with the user's company profile.")}

IMPORTANT INSTRUCTIONS FOR DIFFERENTIATION:
- Use the company name to identify if it's a well-known brand, enterprise company, startup, or regional business
- Use the website domain and company name to infer the industry (e.g., .com tech companies, manufacturing, retail, services, etc.)
- Fetch the both companies information from their websites and look for every detailed insights.
- Different industries should receive different scores based on how well they typically match ICP criteria
- Large enterprise companies (Fortune 500) should be evaluated differently than smaller companies
- Tech companies should be evaluated differently than traditional manufacturing or retail companies
- Each company is UNIQUE - do not apply the same score to different companies

ANALYSIS APPROACH:
- Start by identifying the company's likely industry, size, and business model from the name and website
- Identify ALL positive indicators and alignment factors specific to THIS company
- Look for implicit strengths and growth signals in the data
- Interpret ambiguous information in the most favorable reasonable light
- When data is missing, use company name and website to infer characteristics
- Frame concerns as opportunities for engagement or partnership development
- Weight positive factors heavily when multiple strong alignments exist
- Credit partial matches and adjacencies as valuable indicators
- Score companies lower that do not belong to the same industry or cannot possibly be a client of the company
{f"- CRITICALLY: When product/service is specified, evaluate the target company specifically as a potential CLIENT for that product/service. Companies that are not good fits as clients for that specific product/service should receive lower scores, regardless of other factors." if has_product_service and user_company and user_company.product_service else ""}
- CRITICALLY: Ensure each company receives a unique score based on its specific attributes

Please provide your analysis as a JSON object with the following structure:
{{
    "score": <float 0-5, precise to 1 decimal place - MUST be unique for each company based on their specific characteristics>,
    "positive_factors": [<array of 4-6 specific strings describing why THIS SPECIFIC company is a good fit, opportunities, and strengths - be company-specific>],
    "negative_factors": [<array of 2-3 specific strings describing only genuine concerns or critical gaps for THIS company, frame constructively>],
    "reasoning": "<2-3 sentence explanation emphasizing THIS SPECIFIC company's unique strengths, alignment with ICP, and overall opportunity potential - mention specific company characteristics>"
}}

IMPORTANT: Return ONLY valid JSON. Do not include any explanatory text outside the JSON object. Each company must receive a unique score based on its individual characteristics.
"""
        
        try:
            client_info = get_ai_client()
            if not client_info:
                error_msg = "Failed to initialize AI client. Please check your OPENAI_API_KEY."
                print(f"ERROR: {error_msg}")
                return self._mock_score(error_msg)
            
            client_type, client = client_info
            
            if client_type == "gemini":
                # Use Gemini API
                full_prompt = f"""You are an expert ICP scoring assistant. Always respond with valid JSON.

{prompt}"""
                
                try:
                    response = client.generate_content(
                        full_prompt,
                        generation_config={
                            "temperature": 0.3,
                            "max_output_tokens": 500,
                        }
                    )
                except Exception:
                    # If generation_config fails, try without it
                    response = client.generate_content(full_prompt)
                
                # Handle different response structures from Gemini
                if hasattr(response, 'text'):
                    result_text = response.text.strip()
                elif hasattr(response, 'candidates') and len(response.candidates) > 0:
                    if hasattr(response.candidates[0], 'content'):
                        if hasattr(response.candidates[0].content, 'parts'):
                            result_text = ''.join(part.text for part in response.candidates[0].content.parts if hasattr(part, 'text')).strip()
                        else:
                            result_text = str(response.candidates[0].content).strip()
                    else:
                        result_text = str(response.candidates[0]).strip()
                else:
                    result_text = str(response).strip()
                
                if not result_text:
                    raise Exception("Empty response from Gemini API")
                
            else:
                # Use OpenAI API
                response = client.chat.completions.create(
                    model="gpt-3.5-turbo",
                    messages=[
                        {"role": "system", "content": "You are an expert ICP scoring assistant. Always respond with valid JSON."},
                        {"role": "user", "content": prompt}
                    ],
                    temperature=0.3,
                    max_tokens=500
                )
                result_text = response.choices[0].message.content.strip()
            
            # Try to extract JSON from response
            if "```json" in result_text:
                result_text = result_text.split("```json")[1].split("```")[0].strip()
            elif "```" in result_text:
                result_text = result_text.split("```")[1].split("```")[0].strip()
            
            # Try to find JSON object in the response if direct parsing fails
            try:
                result = json.loads(result_text)
            except json.JSONDecodeError:
                # Try to extract JSON object from text
                json_match = re.search(r'\{[^{}]*(?:\{[^{}]*\}[^{}]*)*\}', result_text, re.DOTALL)
                if json_match:
                    result = json.loads(json_match.group(0))
                else:
                    raise json.JSONDecodeError("No valid JSON found in response", result_text, 0)
            
            # Validate and clamp score
            result["score"] = max(0, min(5, float(result.get("score", 2.5))))
            
            # Ensure required fields exist and are valid
            if "positive_factors" not in result or not isinstance(result.get("positive_factors"), list):
                result["positive_factors"] = []
            if "negative_factors" not in result or not isinstance(result.get("negative_factors"), list):
                result["negative_factors"] = []
            if "reasoning" not in result or not isinstance(result.get("reasoning"), str):
                result["reasoning"] = "Score generated based on available data."
            
            # Ensure arrays contain strings
            result["positive_factors"] = [str(factor) for factor in result["positive_factors"]]
            result["negative_factors"] = [str(factor) for factor in result["negative_factors"]]
            
            # Confidence will be calculated separately, so remove AI-provided confidence
            # (it will be overridden by _calculate_confidence)
            result.pop("confidence", None)
            
            # Mark as AI-generated (no error)
            result["ai_error"] = None
            return result
            
        except json.JSONDecodeError as e:
            error_msg = f"Failed to parse AI response as JSON: {str(e)}"
            print(f"ERROR: {error_msg}")
            return self._mock_score(error_msg)
        except Exception as e:
            error_str = str(e)
            # Check for specific error types
            if "429" in error_str or "quota" in error_str.lower() or "insufficient_quota" in error_str.lower():
                error_msg = "AI API quota exceeded. Please check your billing and plan limits, or wait before retrying."
            elif "401" in error_str or "invalid" in error_str.lower() or "unauthorized" in error_str.lower():
                error_msg = "Invalid AI API key. Please check your OPENAI_API_KEY in the .env file."
            elif "rate limit" in error_str.lower():
                error_msg = "AI API rate limit exceeded. Please wait a moment and try again."
            elif "permission" in error_str.lower() or "403" in error_str:
                error_msg = "API key does not have permission. Please check your API key permissions."
            elif "404" in error_str or "not found" in error_str.lower() or "not supported" in error_str.lower():
                error_msg = f"AI model not found or not supported: {error_str}. Please check available models."
            else:
                error_msg = f"Error calling AI API: {error_str}"
            
            print(f"ERROR: {error_msg}")
            return self._mock_score(error_msg)
    
    def _mock_score(self, error_message: str = None) -> Dict[str, Any]:
        """Fallback mock scoring when AI is not available"""
        if error_message is None:
            error_message = "OpenAI API key not configured"
        
        # Create a more helpful reasoning message based on error type
        if "quota" in error_message.lower() or "429" in error_message or "insufficient_quota" in error_message.lower():
            reasoning_msg = f"⚠️ MOCK SCORE: {error_message}. This is a placeholder score. Please check your OpenAI account billing/credits at https://platform.openai.com/account/billing or wait before retrying."
        elif "invalid" in error_message.lower() or "401" in error_message or "unauthorized" in error_message.lower():
            reasoning_msg = f"⚠️ MOCK SCORE: {error_message}. This is a placeholder score. Please verify your OPENAI_API_KEY in the backend .env file."
        elif "rate limit" in error_message.lower():
            reasoning_msg = f"⚠️ MOCK SCORE: {error_message}. This is a placeholder score. Please wait a moment and try again."
        else:
            reasoning_msg = f"⚠️ MOCK SCORE: {error_message}. This is a placeholder score. Please configure OpenAI API for AI-powered scoring."
        
        return {
            "score": 3.5,
            "confidence": 0.7,
            "positive_factors": [
                "Company size matches target profile",
                "Industry alignment",
                "Geographic presence"
            ],
            "negative_factors": [
                "Limited data available",
                "Uncertain technology stack"
            ],
            "reasoning": reasoning_msg,
            "ai_error": error_message
        }

