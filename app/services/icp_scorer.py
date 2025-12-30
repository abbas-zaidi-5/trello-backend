from typing import List, Dict, Any, Optional, Tuple
from sqlalchemy.orm import Session
from app.models import User, TargetCompany, UserCompany, GuidanceRule, CaseStudy
from app.services.web_scraper import WebScraper
import json
import re
from pathlib import Path
from dotenv import load_dotenv
import os

proxy_vars_to_remove = [
    'HTTP_PROXY', 'HTTPS_PROXY', 'http_proxy', 'https_proxy', 
    'OPENAI_PROXY', 'ALL_PROXY', 'all_proxy',
    'NO_PROXY', 'no_proxy', 'REQUESTS_CA_BUNDLE', 'CURL_CA_BUNDLE'
]

# Remove and set to empty string before any imports
for var in proxy_vars_to_remove:
    if var in os.environ:
        del os.environ[var]
    os.environ[var] = ''  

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
        self.web_scraper = WebScraper()
    
    def score_company(
        self,
        user: User,
        target_company: TargetCompany,
        user_company: Optional[UserCompany] = None,
        guidance_rules: Optional[List[GuidanceRule]] = None,
        case_studies: Optional[List[CaseStudy]] = None,
        is_regenerate: bool = False,
        target_company_context: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Generate ICP score for a target company using two-pass AI system
        
        Pass 1: Build ICP Rubric from seller inputs
        Pass 2: Score prospect against the rubric
        
        Args:
            user: The user requesting the score
            target_company: The company to score
            user_company: Optional user's company profile
            guidance_rules: Optional list of guidance rules
            case_studies: Optional list of case studies
            is_regenerate: If True, indicates this is a regeneration and fresh research should be done
        """
        # Check if API key is available
        api_key = os.getenv("OPENAI_API_KEY")
        if not api_key:
            error_msg = "AI API key not configured. Please set OPENAI_API_KEY in your .env file."
            print(f"ERROR: {error_msg}")
            return self._mock_score(error_msg)
        
        # Pass 1: Build ICP Rubric
        try:
            icp_rubric = self._build_icp_rubric(
                user_company,
                guidance_rules,
                case_studies,
                is_regenerate
            )
            
            if not icp_rubric or icp_rubric.get("error"):
                # If rubric building failed, fall back to old method
                print("WARNING: ICP rubric building failed, falling back to legacy scoring method")
                return self._fallback_score_company(
                    user, target_company, user_company, guidance_rules, case_studies, is_regenerate
                )
        except Exception as e:
            # If rubric building throws an exception, fall back to old method
            print(f"WARNING: Exception during ICP rubric building: {str(e)}, falling back to legacy scoring method")
            return self._fallback_score_company(
                user, target_company, user_company, guidance_rules, case_studies, is_regenerate
            )
        
        # Pass 2: Score prospect against rubric
        # Normalize prospect company data into structured JSON
        prospect_intelligence = self._normalize_company_intelligence(target_company, is_regenerate, target_company_context)
        
        # Generate score using AI three times and select the best match
        score_results = self._generate_multiple_scores_with_rubric(
            icp_rubric,
            prospect_intelligence,
            user_company,
            target_company,
            is_regenerate,
            num_attempts=3,
            target_company_context=target_company_context
        )
        
        # Select the score: use mode (most frequent) if available, otherwise use lowest score
        if not score_results:
            # If all attempts failed, return a mock score
            score_result = self._mock_score("All scoring attempts failed")
        else:
            score_result = self._select_best_score(score_results)
        
        # Calculate confidence based on data completeness
        confidence, confidence_breakdown = self._calculate_confidence_v2(
            target_company,
            user_company,
            guidance_rules,
            case_studies,
            prospect_intelligence
        )
        
        # Override AI-provided confidence with calculated confidence
        score_result["confidence"] = confidence
        score_result["confidence_breakdown"] = confidence_breakdown
        
        return score_result
    
    def _fallback_score_company(
        self,
        user: User,
        target_company: TargetCompany,
        user_company: Optional[UserCompany] = None,
        guidance_rules: Optional[List[GuidanceRule]] = None,
        case_studies: Optional[List[CaseStudy]] = None,
        is_regenerate: bool = False,
        target_company_context: Optional[str] = None
    ) -> Dict[str, Any]:
        """Fallback to old scoring method if rubric building fails"""
        # Build context from user data
        context, has_product_service = self._build_context(user_company, guidance_rules, case_studies)
        
        # Build company data
        company_data = self._build_company_data(target_company)
        
        # Add target company context to company data if provided
        if target_company_context:
            company_data += f"\n\nUSER-PROVIDED TARGET COMPANY CONTEXT:\n{target_company_context}\n\nThis context was provided by the user and should be given significant weight in your evaluation."
        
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
        
        # Calculate confidence based on data completeness (using old method for fallback)
        confidence = self._calculate_confidence(
            target_company,
            user_company,
            guidance_rules,
            case_studies
        )
        
        # Override AI-provided confidence with calculated confidence
        score_result["confidence"] = confidence
        # Fallback method doesn't provide detailed breakdown, use empty dict
        score_result["confidence_breakdown"] = {}
        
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
    
    def _extract_company_data_with_ai(self, text_data: str) -> Dict[str, Any]:
        """
        Use AI to extract structured company data from English text.
        Returns a dictionary with firmographics, industry, business_model, etc.
        """
        if not text_data or len(text_data.strip()) < 10:
            return {}
        
        extraction_prompt = f"""Extract structured company information from the following text. Return ONLY valid JSON matching this normalized Company Intelligence schema:

{{
  "firmographics": {{
    "company_name": "string or null",
    "website": "string or null",
    "employee_count": number or null,
    "number_of_offices": number or null,
    "geographic_presence": ["string"] or null,
    "revenue": "string or null",
    "founded_year": number or null,
    "headquarters": "string or null"
  }},
  "industry": ["string"] or null,
  "business_model": "string or null",
  "operations": {{
    "products_services": ["string"] or null,
    "target_market": "string or null",
    "customer_segments": ["string"] or null,
    "revenue_model": "string or null"
  }},
  "growth_signals": [
    {{
      "type": "string (e.g., hiring, funding, expansion, partnership)",
      "data": "string description",
      "signal": "string (low, medium, high)"
    }}
  ] or null,
  "tech_signals": [
    {{
      "type": "string (e.g., tech_stack, api_usage, cloud_adoption)",
      "data": "string description",
      "signal": "string (low, medium, high)"
    }}
  ] or null
}}

IMPORTANT:
- Extract all available information from the text
- For growth_signals and tech_signals, create structured objects with type, data, and signal strength
- If information is missing, use null (not empty strings or empty arrays)
- Industry should be an array of industry names/categories
- Be specific and evidence-based

Text to extract from:
{text_data}

Return ONLY the JSON object, no other text."""

        try:
            client_info = get_ai_client()
            if not client_info:
                print("WARNING: AI client not available for data extraction. Using fallback parsing.")
                return {}
            
            client_type, client = client_info
            
            if client_type == "gemini":
                full_prompt = f"""You are a data extraction assistant. Extract structured company information from text. Always respond with valid JSON only.

{extraction_prompt}"""
                try:
                    response = client.generate_content(
                        full_prompt,
                        generation_config={
                            "temperature": 0.1,
                            "max_output_tokens": 1000,
                        }
                    )
                except Exception:
                    response = client.generate_content(full_prompt)
                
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
            else:
                # Use OpenAI API
                response = client.chat.completions.create(
                    model="gpt-3.5-turbo",
                    messages=[
                        {"role": "system", "content": "You are a data extraction assistant. Extract structured company information from text. Always respond with valid JSON only."},
                        {"role": "user", "content": extraction_prompt}
                    ],
                    temperature=0.1,
                    max_tokens=1000
                )
                result_text = response.choices[0].message.content.strip()
            
            # Extract JSON from response
            if "```json" in result_text:
                result_text = result_text.split("```json")[1].split("```")[0].strip()
            elif "```" in result_text:
                result_text = result_text.split("```")[1].split("```")[0].strip()
            
            # Parse JSON
            try:
                extracted_data = json.loads(result_text)
                print(f"AI extracted data: {json.dumps(extracted_data, indent=2)}")
                return extracted_data
            except json.JSONDecodeError:
                # Try to extract JSON object from text
                json_match = re.search(r'\{[^{}]*(?:\{[^{}]*\}[^{}]*)*\}', result_text, re.DOTALL)
                if json_match:
                    extracted_data = json.loads(json_match.group(0))
                    print(f"AI extracted data (from regex): {json.dumps(extracted_data, indent=2)}")
                    return extracted_data
                else:
                    print(f"WARNING: Failed to parse AI extraction response: {result_text[:200]}")
                    return {}
        except Exception as e:
            print(f"WARNING: AI extraction failed: {str(e)}. Using fallback parsing.")
            return {}
    
    def _normalize_company_intelligence(self, target_company: TargetCompany, is_regenerate: bool = False, target_company_context: Optional[str] = None) -> Dict[str, Any]:
        """
        Normalize company data into structured JSON format for LLM consumption.
        Uses AI to extract structured data from text when available.
        This represents the "Prospect Company Intelligence" with evidence and source URLs.
        """
        intelligence = {
            "firmographics": {},
            "industry": None,
            "business_model": None,
            "operations": {},
            "growth_signals": [],
            "tech_signals": [],
            "evidence": [],
            "unknowns": []
        }
        
        # Collect all available text data for AI extraction
        text_parts = []
        
        # Firmographics from database
        if target_company.company_name:
            intelligence["firmographics"]["company_name"] = target_company.company_name
            text_parts.append(f"Company name: {target_company.company_name}")
        
        if target_company.company_website:
            intelligence["firmographics"]["website"] = target_company.company_website
            intelligence["evidence"].append({
                "type": "website",
                "source": target_company.company_website,
                "data": "Company website URL"
            })
            text_parts.append(f"Website: {target_company.company_website}")
        
        if target_company.employee_count is not None:
            intelligence["firmographics"]["employee_count"] = target_company.employee_count
            text_parts.append(f"Employee count: {target_company.employee_count}")
        
        if target_company.number_of_offices is not None:
            intelligence["firmographics"]["number_of_offices"] = target_company.number_of_offices
            text_parts.append(f"Number of offices: {target_company.number_of_offices}")
        
        # Industry from database
        if target_company.industries:
            if isinstance(target_company.industries, list):
                intelligence["industry"] = target_company.industries
                text_parts.append(f"Industries: {', '.join(target_company.industries)}")
            else:
                intelligence["industry"] = [target_company.industries] if target_company.industries else []
                text_parts.append(f"Industry: {target_company.industries}")
        else:
            intelligence["unknowns"].append("Industry classification")
        
        # Geographic presence from database
        if target_company.geographic_presence:
            if isinstance(target_company.geographic_presence, list):
                intelligence["firmographics"]["geographic_presence"] = target_company.geographic_presence
                text_parts.append(f"Geographic presence: {', '.join(target_company.geographic_presence)}")
            else:
                intelligence["firmographics"]["geographic_presence"] = [target_company.geographic_presence]
                text_parts.append(f"Geographic presence: {target_company.geographic_presence}")
        else:
            intelligence["unknowns"].append("Geographic presence")
        
        # Additional data from database
        if target_company.additional_data:
            try:
                if isinstance(target_company.additional_data, dict):
                    intelligence.update(target_company.additional_data)
                    text_parts.append(f"Additional data: {json.dumps(target_company.additional_data)}")
            except (TypeError, ValueError):
                pass
        
        # Add target company context if provided (user-provided context about the target company)
        if target_company_context:
            intelligence["user_provided_context"] = target_company_context
            intelligence["evidence"].append({
                "type": "user_context",
                "source": "user_input",
                "data": target_company_context
            })
            text_parts.append(f"User-provided context: {target_company_context}")
        
        # Deep web scraping: Get comprehensive company information from the web
        # This is for prospect companies - perform deep scraping
        if is_regenerate or not target_company.additional_data or not target_company.additional_data.get("scraped_data"):
            print(f"Deep scraping company information for: {target_company.company_name}")
            try:
                scraped_intelligence = self.web_scraper.scrape_company_info(
                    company_name=target_company.company_name,
                    website_url=target_company.company_website,
                    deep_scrape=True  # Deep scraping for prospects
                )
                
                # Merge scraped intelligence into main intelligence
                if scraped_intelligence:
                    # Merge firmographics
                    if scraped_intelligence.get("firmographics"):
                        for key, value in scraped_intelligence["firmographics"].items():
                            if value is not None:
                                if key not in intelligence["firmographics"] or intelligence["firmographics"][key] is None:
                                    intelligence["firmographics"][key] = value
                                elif isinstance(value, list) and isinstance(intelligence["firmographics"][key], list):
                                    # Merge lists
                                    combined = list(set(intelligence["firmographics"][key] + value))
                                    intelligence["firmographics"][key] = combined
                    
                    # Merge industry
                    if scraped_intelligence.get("industry") and not intelligence["industry"]:
                        intelligence["industry"] = scraped_intelligence["industry"]
                    
                    # Merge business_model
                    if scraped_intelligence.get("business_model") and not intelligence["business_model"]:
                        intelligence["business_model"] = scraped_intelligence["business_model"]
                    
                    # Merge operations
                    if scraped_intelligence.get("operations"):
                        for key, value in scraped_intelligence["operations"].items():
                            if value is not None:
                                intelligence["operations"][key] = value
                    
                    # Merge growth_signals
                    if scraped_intelligence.get("growth_signals"):
                        intelligence["growth_signals"].extend(scraped_intelligence["growth_signals"])
                    
                    # Merge tech_signals
                    if scraped_intelligence.get("tech_signals"):
                        intelligence["tech_signals"].extend(scraped_intelligence["tech_signals"])
                    
                    # Merge evidence (with source URLs)
                    if scraped_intelligence.get("evidence"):
                        intelligence["evidence"].extend(scraped_intelligence["evidence"])
                    
                    # Merge unknowns
                    if scraped_intelligence.get("unknowns"):
                        for unknown in scraped_intelligence["unknowns"]:
                            if unknown not in intelligence["unknowns"]:
                                intelligence["unknowns"].append(unknown)
                    
                    # Build text content from evidence for AI extraction
                    evidence_text = []
                    for evidence in scraped_intelligence.get("evidence", []):
                        if evidence.get("data"):
                            evidence_text.append(f"Source: {evidence.get('source', 'unknown')}\n{evidence.get('data', '')}")
                    
                    if evidence_text:
                        text_parts.append(f"\n--- Deep Scraped Information (Multiple Pages) ---\n" + "\n\n".join(evidence_text))
                    
                    print(f"Successfully deep scraped {len(scraped_intelligence.get('evidence', []))} pages with evidence")
            except Exception as e:
                print(f"Deep web scraping error (non-fatal): {str(e)}")
                # Continue without scraped data - this is not a fatal error
        
        # Use AI to extract additional structured data from all text
        combined_text = "\n".join(text_parts)
        if combined_text and len(combined_text.strip()) > 20:
            ai_extracted = self._extract_company_data_with_ai(combined_text)
            
            # Merge AI-extracted data with existing intelligence (AI data takes precedence for missing fields)
            if ai_extracted:
                # Merge firmographics
                if "firmographics" in ai_extracted and ai_extracted["firmographics"]:
                    for key, value in ai_extracted["firmographics"].items():
                        if value is not None and (key not in intelligence["firmographics"] or intelligence["firmographics"][key] is None):
                            intelligence["firmographics"][key] = value
                
                # Merge industry (prefer AI if database doesn't have it)
                if "industry" in ai_extracted and ai_extracted["industry"]:
                    if not intelligence["industry"] or len(intelligence["industry"]) == 0:
                        intelligence["industry"] = ai_extracted["industry"] if isinstance(ai_extracted["industry"], list) else [ai_extracted["industry"]]
                
                # Merge business_model
                if "business_model" in ai_extracted and ai_extracted["business_model"]:
                    if not intelligence["business_model"]:
                        intelligence["business_model"] = ai_extracted["business_model"]
                
                # Merge operations
                if "operations" in ai_extracted and ai_extracted["operations"]:
                    for key, value in ai_extracted["operations"].items():
                        if value is not None:
                            intelligence["operations"][key] = value
                
                # Merge growth_signals
                if "growth_signals" in ai_extracted and ai_extracted["growth_signals"]:
                    if isinstance(ai_extracted["growth_signals"], list):
                        intelligence["growth_signals"].extend(ai_extracted["growth_signals"])
                    else:
                        intelligence["growth_signals"].append(str(ai_extracted["growth_signals"]))
                
                # Merge tech_signals
                if "tech_signals" in ai_extracted and ai_extracted["tech_signals"]:
                    if isinstance(ai_extracted["tech_signals"], list):
                        intelligence["tech_signals"].extend(ai_extracted["tech_signals"])
                    else:
                        intelligence["tech_signals"].append(str(ai_extracted["tech_signals"]))
        
        return intelligence
    
    def _build_icp_rubric(
        self,
        user_company: Optional[UserCompany],
        guidance_rules: Optional[List[GuidanceRule]],
        case_studies: Optional[List[CaseStudy]],
        is_regenerate: bool = False
    ) -> Optional[Dict[str, Any]]:
        """
        Pass 1: Build ICP Rubric from seller inputs.
        Returns a structured ICP rubric JSON or None if building fails.
        """
        try:
            # Build seller context
            seller_company_name = user_company.company_name if user_company else ""
            seller_website = user_company.company_website if user_company else ""
            product_service = user_company.product_service if user_company else ""
            
            # Build seller company intelligence (light scraping - normalized)
            seller_intelligence = self._normalize_seller_intelligence(user_company)
            
            # Build guidance text
            guidance_text = ""
            if guidance_rules:
                guidance_parts = []
                for rule in guidance_rules:
                    rule_desc = rule.description or rule.rule_type
                    try:
                        rule_value = json.dumps(rule.rule_value) if rule.rule_value else "{}"
                    except (TypeError, ValueError):
                        rule_value = str(rule.rule_value) if rule.rule_value else "{}"
                    guidance_parts.append(f"{rule_desc}: {rule_value}")
                guidance_text = "\n".join(guidance_parts)
            
            # Build case study excerpts
            case_study_text = ""
            if case_studies:
                case_parts = []
                for case_study in case_studies:
                    if case_study.extracted_text:
                        # Use first 1000 chars of each case study
                        text = case_study.extracted_text[:1000]
                        case_parts.append(f"{case_study.filename}:\n{text}")
                case_study_text = "\n\n".join(case_parts)
            
            # Build Pass 1 prompt
            pass1_prompt = self._build_pass1_prompt(
                seller_company_name,
                seller_website,
                product_service,
                seller_intelligence,
                guidance_text,
                case_study_text
            )
            
            
            # Call AI to generate rubric
            client_info = get_ai_client()
            if not client_info:
                return None
            
            client_type, client = client_info
            
            if client_type == "gemini":
                full_prompt = f"""You are an ICP scoring engine for B2B sales teams. Always respond with valid JSON.

{pass1_prompt}"""
                try:
                    response = client.generate_content(
                        full_prompt,
                        generation_config={
                            "temperature": 0.2,
                            "max_output_tokens": 1000,
                        }
                    )
                except Exception:
                    response = client.generate_content(full_prompt)
                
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
            else:
                # OpenAI
                response = client.chat.completions.create(
                    model="gpt-3.5-turbo",
                    messages=[
                        {
                            "role": "system",
                            "content": """You are an ICP scoring engine for B2B sales teams. 
You must:
- Infer an Ideal Customer Profile (ICP) dynamically from seller inputs.
- Base all reasoning ONLY on data provided in the prompt.
- Never assume you can browse the internet.
- Clearly label assumptions when data is missing.
- Prefer explicit evidence over inference.
- Always return valid JSON matching the requested schema.
- Do not include explanatory text outside JSON."""
                        },
                        {"role": "user", "content": pass1_prompt}
                    ],
                    temperature=0.2,
                    max_tokens=1000
                )
                result_text = response.choices[0].message.content.strip()
            
            # Extract JSON
            if "```json" in result_text:
                result_text = result_text.split("```json")[1].split("```")[0].strip()
            elif "```" in result_text:
                result_text = result_text.split("```")[1].split("```")[0].strip()
            
            try:
                rubric = json.loads(result_text)
                # Validate rubric has required fields
                if not isinstance(rubric, dict):
                    return None
                # Check if it has at least some expected fields
                if "ideal_industries" not in rubric and "scoring_dimensions" not in rubric:
                    print("WARNING: ICP rubric missing required fields, falling back to legacy method")
                    return None
                return rubric
            except json.JSONDecodeError:
                json_match = re.search(r'\{[^{}]*(?:\{[^{}]*\}[^{}]*)*\}', result_text, re.DOTALL)
                if json_match:
                    try:
                        rubric = json.loads(json_match.group(0))
                        if "ideal_industries" not in rubric and "scoring_dimensions" not in rubric:
                            return None
                        return rubric
                    except:
                        return None
                return None
                
        except Exception as e:
            print(f"ERROR: Failed to build ICP rubric: {str(e)}")
            return None
    
    def _normalize_seller_intelligence(self, user_company: Optional[UserCompany]) -> Dict[str, Any]:
        """Normalize seller company data into structured JSON"""
        intelligence = {
            "firmographics": {},
            "industry": None,
            "business_model": None,
            "operations": {},
            "evidence": [],
            "unknowns": []
        }
        
        if user_company:
            if user_company.company_name:
                intelligence["firmographics"]["company_name"] = user_company.company_name
            if user_company.company_website:
                intelligence["firmographics"]["website"] = user_company.company_website
                intelligence["evidence"].append({
                    "type": "website",
                    "source": user_company.company_website,
                    "data": "Seller company website URL"
                })
            if user_company.product_service:
                intelligence["operations"]["product_service"] = user_company.product_service
            
            if user_company.company_name or user_company.company_website:
                print(f"Light scraping user company information for: {user_company.company_name}")
                try:
                    scraped_intelligence = self.web_scraper.scrape_company_info(
                        company_name=user_company.company_name,
                        website_url=user_company.company_website,
                        deep_scrape=False  # Light scraping for seller
                    )
                    
                    # Merge scraped intelligence
                    if scraped_intelligence:
                        # Merge firmographics
                        if scraped_intelligence.get("firmographics"):
                            for key, value in scraped_intelligence["firmographics"].items():
                                if value is not None:
                                    if key not in intelligence["firmographics"] or intelligence["firmographics"][key] is None:
                                        intelligence["firmographics"][key] = value
                        
                        # Merge industry
                        if scraped_intelligence.get("industry") and not intelligence["industry"]:
                            intelligence["industry"] = scraped_intelligence["industry"]
                        
                        # Merge business_model
                        if scraped_intelligence.get("business_model") and not intelligence["business_model"]:
                            intelligence["business_model"] = scraped_intelligence["business_model"]
                        
                        # Merge operations
                        if scraped_intelligence.get("operations"):
                            for key, value in scraped_intelligence["operations"].items():
                                if value is not None:
                                    intelligence["operations"][key] = value
                        
                        # Merge evidence (with source URLs)
                        if scraped_intelligence.get("evidence"):
                            intelligence["evidence"].extend(scraped_intelligence["evidence"])
                        
                        print(f"Successfully light scraped user company with {len(scraped_intelligence.get('evidence', []))} evidence sources")
                except Exception as e:
                    print(f"Light web scraping error for user company (non-fatal): {str(e)}")
                    # Continue without scraped data - this is not a fatal error
        
        return intelligence
    
    def _build_pass1_prompt(
        self,
        seller_company_name: str,
        seller_website: str,
        product_service: str,
        seller_intelligence: Dict[str, Any],
        guidance_text: str,
        case_study_text: str
    ) -> str:
        """Build Pass 1 prompt for ICP Rubric Builder"""
        return f"""TASK: Build an Ideal Customer Profile (ICP) rubric.

SELLER CONTEXT:
Seller company name: {seller_company_name or "Not provided"}
Seller website: {seller_website or "Not provided"}
Product or service sold: {product_service or "Not provided"}

OPTIONAL SELLER GUIDANCE:
{guidance_text if guidance_text else "None provided"}

SELLER COMPANY DATA (SCRAPED / EXTRACTED):
{json.dumps(seller_intelligence, indent=2)}

CASE STUDIES OR SUPPORTING MATERIAL (IF ANY):
{case_study_text if case_study_text else "None provided"}

INSTRUCTIONS:
1. Infer the Ideal Customer Profile based ONLY on the seller context above.
2. Identify who is most likely to buy this product successfully.
3. Be explicit about assumptions if information is missing.
4. Define clear signals for good fit and bad fit.
5. Assign relative importance (weights) to scoring dimensions.

Return a JSON object with the following structure:
{{
    "ideal_industries": [<array of industry names or categories>],
    "ideal_company_size": {{
        "min_employees": <number or null>,
        "max_employees": <number or null>,
        "description": "<text description>"
    }},
    "target_geographies": [<array of countries/regions or "global">],
    "buyer_personas": [<array of buyer persona descriptions>],
    "key_pains_solved": [<array of pain points this product/service addresses>],
    "disqualifiers": [<array of criteria that would disqualify a prospect>],
    "scoring_dimensions": {{
        "industry_fit": {{"weight": <0.0-1.0>, "description": "<text>"}},
        "size_fit": {{"weight": <0.0-1.0>, "description": "<text>"}},
        "geography_fit": {{"weight": <0.0-1.0>, "description": "<text>"}},
        "pain_fit": {{"weight": <0.0-1.0>, "description": "<text>"}},
        "buying_likelihood": {{"weight": <0.0-1.0>, "description": "<text>"}},
        "tech_readiness": {{"weight": <0.0-1.0>, "description": "<text>"}}
    }},
    "assumptions": [<array of assumptions made due to missing data>]
}}

IMPORTANT: Return ONLY valid JSON. Do not include any explanatory text outside the JSON object."""
    
    def _build_pass2_prompt(
        self,
        product_service: str,
        icp_rubric: Dict[str, Any],
        prospect_intelligence: Dict[str, Any],
        is_regenerate: bool = False,
        target_company_context: Optional[str] = None
    ) -> str:
        """Build Pass 2 prompt for ICP Scorer"""
        regenerate_note = "\n\nIMPORTANT: This is a REGENERATION request. Please perform FRESH research on the company using the provided website URL. Do not rely on previous assessments - conduct a new, thorough evaluation based on current information." if is_regenerate else ""
        
        user_context_section = ""
        if target_company_context:
            user_context_section = f"""
USER-PROVIDED TARGET COMPANY CONTEXT:
{target_company_context}

This context was provided by the user and should be given significant weight in your evaluation. Use this information to better understand the target company's specific situation, needs, or characteristics.
"""
        
        return f"""TASK: Score a prospect company against an ICP rubric.

SELLER PRODUCT / SERVICE CONTEXT:
{product_service or "Not specified"}

ICP RUBRIC:
{json.dumps(icp_rubric, indent=2)}

PROSPECT COMPANY INTELLIGENCE:
{json.dumps(prospect_intelligence, indent=2)}
{user_context_section}{regenerate_note}

INSTRUCTIONS:
1. Score the prospect's overall ICP fit from 0.0 to 5.0 (1 decimal). Use an optimistic, opportunity-focused approach. When data is ambiguous, interpret favorably unless there's clear evidence of misalignment.
2. Evaluate fit across these dimensions:
   - Industry Fit
   - Company Size Fit
   - Geography Fit
   - Pain / Use-Case Fit
   - Buying Likelihood
   - Tech / Operational Readiness
3. Base all factors on provided evidence. If user-provided context is available, give it significant weight in your evaluation.
4. Clearly label assumptions where evidence is missing.
5. List concrete positives and negatives relevant to THIS product. Emphasize opportunities and strengths.
6. Provide a confidence percentage that reflects data completeness and certainty.
7. SCORING PHILOSOPHY: Focus on identifying positive indicators and growth potential. Score companies HIGHER when they show alignment with ICP criteria, even if some data is missing. Default to opportunity-oriented scoring unless there are clear disqualifiers.

Return a JSON object with the following structure:
{{
    "score": <float 0.0-5.0, precise to 1 decimal place - use OPTIMISTIC scoring: default to 3.5-4.5 for companies with ANY alignment, only score below 3.0 if there are clear disqualifiers>,
    "dimension_scores": {{
        "industry_fit": <float 0.0-5.0>,
        "size_fit": <float 0.0-5.0>,
        "geography_fit": <float 0.0-5.0>,
        "pain_fit": <float 0.0-5.0>,
        "buying_likelihood": <float 0.0-5.0>,
        "tech_readiness": <float 0.0-5.0>
    }},
    "positive_factors": [<array of 4-6 specific strings with evidence citations - emphasize opportunities and strengths>],
    "negative_factors": [<array of 2-3 specific strings with risks and mitigation - only include if significant concerns exist>],
    "reasoning": "<detailed explanation with evidence backing - emphasize alignment and opportunities>",
    "assumptions": [<array of assumptions made due to missing data>],
    "unknowns_to_verify": [<array of unknowns that should be verified>],
    "recommended_next_actions": [<array of recommended next steps>],
    "confidence_explanation": "<explanation of confidence level and data completeness>"
}}

IMPORTANT: Return ONLY valid JSON. Do not include any explanatory text outside the JSON object."""
    
    def _generate_multiple_scores_with_rubric(
        self,
        icp_rubric: Dict[str, Any],
        prospect_intelligence: Dict[str, Any],
        user_company: Optional[UserCompany],
        target_company: TargetCompany,
        is_regenerate: bool = False,
        num_attempts: int = 3,
        target_company_context: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """Generate multiple ICP scores using rubric and return all successful attempts."""
        results = []
        product_service = user_company.product_service if user_company else ""
        
        for attempt in range(num_attempts):
            try:
                result = self._generate_score_with_rubric(
                    product_service,
                    icp_rubric,
                    prospect_intelligence,
                    target_company,
                    is_regenerate,
                    attempt_number=attempt + 1,
                    target_company_context=target_company_context
                )
                # Only add successful results (no ai_error or ai_error is None)
                if result and (not result.get("ai_error") or result.get("ai_error") is None):
                    results.append(result)
            except Exception as e:
                print(f"ERROR: Attempt {attempt + 1} failed: {str(e)}")
                continue
        
        return results
    
    def _generate_score_with_rubric(
        self,
        product_service: str,
        icp_rubric: Dict[str, Any],
        prospect_intelligence: Dict[str, Any],
        target_company: TargetCompany,
        is_regenerate: bool = False,
        attempt_number: int = 1,
        target_company_context: Optional[str] = None
    ) -> Dict[str, Any]:
        """Use AI to generate ICP score using rubric (Pass 2)."""
        
        # Check if API key is available
        api_key = os.getenv("OPENAI_API_KEY")
        if not api_key:
            error_msg = "AI API key not configured. Please set OPENAI_API_KEY in your .env file."
            print(f"ERROR: {error_msg}")
            return self._mock_score(error_msg)
        
        # Build Pass 2 prompt
        prompt = self._build_pass2_prompt(
            product_service,
            icp_rubric,
            prospect_intelligence,
            is_regenerate,
            target_company_context
        )
        try:
            client_info = get_ai_client()
            if not client_info:
                error_msg = "Failed to initialize AI client. Please check your OPENAI_API_KEY."
                print(f"ERROR: {error_msg}")
                return self._mock_score(error_msg)
            
            client_type, client = client_info
            
            system_prompt = """You are an ICP scoring engine for B2B sales teams. 
You must:
- Infer an Ideal Customer Profile (ICP) dynamically from seller inputs.
- Evaluate a prospect company against that ICP.
- Base all reasoning ONLY on data provided in the prompt.
- Never assume you can browse the internet.
- Clearly label assumptions when data is missing.
- Prefer explicit evidence over inference.
- Be precise, neutral, and practical for sales use.
- Always return valid JSON matching the requested schema.
- Do not include explanatory text outside JSON."""
            
            if client_type == "gemini":
                full_prompt = f"""{system_prompt}

{prompt}"""
                try:
                    response = client.generate_content(
                        full_prompt,
                        generation_config={
                            "temperature": 0.1,
                            "max_output_tokens": 1500,
                        }
                    )
                except Exception:
                    response = client.generate_content(full_prompt)
                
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
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": prompt}
                    ],
                    temperature=0.1,
                    max_tokens=1500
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
            
            # Extract dimension scores if available for confidence calculation
            if "dimension_scores" in result:
                # Store dimension scores for potential use (can be used for weighted average)
                dimension_scores = result.get("dimension_scores", {})
                # If rubric has weights, we could calculate weighted score here
                # For now, we'll use the overall score provided by AI
            
            # Handle optional new fields (assumptions, unknowns, recommendations)
            # These are stored but may not be displayed in frontend yet
            if "assumptions" not in result:
                result["assumptions"] = []
            if "unknowns_to_verify" not in result:
                result["unknowns_to_verify"] = []
            if "recommended_next_actions" not in result:
                result["recommended_next_actions"] = []
            if "confidence_explanation" not in result:
                result["confidence_explanation"] = ""
            
            # Ensure optional arrays contain strings
            if isinstance(result.get("assumptions"), list):
                result["assumptions"] = [str(a) for a in result["assumptions"]]
            if isinstance(result.get("unknowns_to_verify"), list):
                result["unknowns_to_verify"] = [str(u) for u in result["unknowns_to_verify"]]
            if isinstance(result.get("recommended_next_actions"), list):
                result["recommended_next_actions"] = [str(a) for a in result["recommended_next_actions"]]
            
            # Confidence will be calculated separately, so remove AI-provided confidence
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
    
    def _parse_context_for_confidence(self, context_text: Optional[str]) -> Dict[str, Any]:
        """
        Parse user-provided context text to extract structured data for confidence calculation.
        Looks for patterns like "employee count: 500", "size: 1000", "geography: US", etc.
        """
        parsed = {
            "employee_count": None,
            "geographic_presence": None,
            "industry": None,
            "has_business_model": False,
            "has_additional_info": False
        }
        
        if not context_text:
            return parsed
        
        context_lower = context_text.lower()
        
        # Extract employee count / company size
        import re
        # Look for patterns like "500 employees", "size: 1000", "employee count: 500", etc.
        size_patterns = [
            r'employee[s]?\s*(?:count|size|number)?\s*:?\s*(\d+(?:,\d+)*(?:\s*k|\s*thousand)?)',
            r'size\s*:?\s*(\d+(?:,\d+)*(?:\s*k|\s*thousand)?)',
            r'(\d+(?:,\d+)*(?:\s*k|\s*thousand)?)\s*employee[s]?',
            r'company\s*size\s*:?\s*(\d+(?:,\d+)*(?:\s*k|\s*thousand)?)'
        ]
        for pattern in size_patterns:
            match = re.search(pattern, context_lower)
            if match:
                size_str = match.group(1).replace(',', '').replace(' ', '')
                # Handle 'k' or 'thousand'
                if 'k' in size_str or 'thousand' in size_str:
                    size_str = size_str.replace('k', '').replace('thousand', '').strip()
                    try:
                        parsed["employee_count"] = int(float(size_str) * 1000)
                    except:
                        pass
                else:
                    try:
                        parsed["employee_count"] = int(size_str)
                    except:
                        pass
                if parsed["employee_count"]:
                    break
        
        # Extract geography
        geo_keywords = ['geography', 'location', 'region', 'country', 'office', 'offices', 'presence']
        geo_patterns = [
            r'geography\s*:?\s*([a-z\s,]+)',
            r'location\s*:?\s*([a-z\s,]+)',
            r'region\s*:?\s*([a-z\s,]+)',
            r'country\s*:?\s*([a-z\s,]+)',
            r'office[s]?\s*(?:in|at|located)?\s*:?\s*([a-z\s,]+)',
            r'presence\s*(?:in|at)?\s*:?\s*([a-z\s,]+)'
        ]
        for pattern in geo_patterns:
            match = re.search(pattern, context_lower)
            if match:
                geo = match.group(1).strip()
                # Clean up common words
                geo = re.sub(r'\b(in|at|located|presence|offices?)\b', '', geo).strip()
                if geo and len(geo) > 1:
                    parsed["geographic_presence"] = geo
                    break
        
        # Check for industry mentions
        if any(keyword in context_lower for keyword in ['industry', 'sector', 'vertical', 'market']):
            industry_match = re.search(r'(?:industry|sector|vertical|market)\s*:?\s*([a-z\s,]+)', context_lower)
            if industry_match:
                parsed["industry"] = industry_match.group(1).strip()
        
        # Check for business model info
        if any(keyword in context_lower for keyword in ['business model', 'revenue model', 'b2b', 'b2c', 'saas', 'product', 'service']):
            parsed["has_business_model"] = True
        
        # If context has substantial content, mark as having additional info
        if len(context_text.strip()) > 50:
            parsed["has_additional_info"] = True
        
        return parsed
    
    def _calculate_confidence_v2(
        self,
        target_company: TargetCompany,
        user_company: Optional[UserCompany],
        guidance_rules: Optional[List[GuidanceRule]],
        case_studies: Optional[List[CaseStudy]],
        prospect_intelligence: Dict[str, Any]
    ) -> Tuple[float, Dict[str, Any]]:
        """
        Calculate confidence based on data completeness (new requirements).
        Confidence reflects data certainty, not fit quality.
        Returns: (confidence_score, breakdown_dict)
        """
        confidence = 0.0
        breakdown = {}
        
        # Parse user-provided context if available
        user_context = prospect_intelligence.get("user_provided_context")
        parsed_context = self._parse_context_for_confidence(user_context)
        
        # Industry clarity (15% weight)
        industry_score = 0.0
        if prospect_intelligence.get("industry") and len(prospect_intelligence["industry"]) > 0:
            industry_score = 1.0
        elif target_company.industries:
            industry_score = 0.7
        elif parsed_context.get("industry"):
            industry_score = 0.5  # User provided industry in context
        industry_contribution = industry_score * 0.15
        confidence += industry_contribution
        breakdown["industry_clarity"] = {
            "score": industry_score,
            "weight": 0.15,
            "contribution": industry_contribution,
            "max_contribution": 0.15
        }
        
        # Size data (15% weight)
        size_score = 0.0
        if target_company.employee_count is not None:
            size_score = 1.0
        elif prospect_intelligence.get("firmographics", {}).get("employee_count"):
            size_score = 0.8
        elif parsed_context.get("employee_count"):
            size_score = 0.6  # User provided size in context
        size_contribution = size_score * 0.15
        confidence += size_contribution
        breakdown["size_data"] = {
            "score": size_score,
            "weight": 0.15,
            "contribution": size_contribution,
            "max_contribution": 0.15
        }
        
        # Geography (10% weight)
        geo_score = 0.0
        if target_company.geographic_presence:
            geo_score = 1.0
        elif prospect_intelligence.get("firmographics", {}).get("geographic_presence"):
            geo_score = 0.8
        elif parsed_context.get("geographic_presence"):
            geo_score = 0.6  # User provided geography in context
        geo_contribution = geo_score * 0.10
        confidence += geo_contribution
        breakdown["geography"] = {
            "score": geo_score,
            "weight": 0.10,
            "contribution": geo_contribution,
            "max_contribution": 0.10
        }
        
        # Business model clarity (15% weight)
        business_model_score = 0.0
        if prospect_intelligence.get("business_model"):
            business_model_score = 1.0
        elif target_company.additional_data and isinstance(target_company.additional_data, dict):
            if "business_model" in target_company.additional_data:
                business_model_score = 0.7
        elif parsed_context.get("has_business_model"):
            business_model_score = 0.5  # User mentioned business model in context
        business_model_contribution = business_model_score * 0.15
        confidence += business_model_contribution
        breakdown["business_model"] = {
            "score": business_model_score,
            "weight": 0.15,
            "contribution": business_model_contribution,
            "max_contribution": 0.15
        }
        
        # Hiring data (10% weight)
        hiring_score = 0.0
        if prospect_intelligence.get("growth_signals"):
            # Check if growth signals include hiring/job data
            growth_signals = prospect_intelligence.get("growth_signals", [])
            if any("job" in str(signal).lower() or "hiring" in str(signal).lower() for signal in growth_signals):
                hiring_score = 1.0
        hiring_contribution = hiring_score * 0.10
        confidence += hiring_contribution
        breakdown["hiring_data"] = {
            "score": hiring_score,
            "weight": 0.10,
            "contribution": hiring_contribution,
            "max_contribution": 0.10
        }
        
        # Recent news (10% weight)
        news_score = 0.0
        if prospect_intelligence.get("growth_signals"):
            growth_signals = prospect_intelligence.get("growth_signals", [])
            if any("news" in str(signal).lower() or "press" in str(signal).lower() for signal in growth_signals):
                news_score = 1.0
        news_contribution = news_score * 0.10
        confidence += news_contribution
        breakdown["recent_news"] = {
            "score": news_score,
            "weight": 0.10,
            "contribution": news_contribution,
            "max_contribution": 0.10
        }
        
        # Evidence count (15% weight)
        evidence_count = len(prospect_intelligence.get("evidence", []))
        # Boost evidence if user provided context (counts as additional evidence)
        if parsed_context.get("has_additional_info"):
            evidence_count += 1
        evidence_score = min(1.0, evidence_count / 5.0)  # Cap at 5 evidence sources
        evidence_contribution = evidence_score * 0.15
        confidence += evidence_contribution
        breakdown["evidence_count"] = {
            "score": evidence_score,
            "weight": 0.15,
            "contribution": evidence_contribution,
            "max_contribution": 0.15,
            "evidence_count": evidence_count
        }
        
        # Source diversity (10% weight)
        evidence = prospect_intelligence.get("evidence", [])
        source_types = set(e.get("type", "") for e in evidence)
        diversity_score = min(1.0, len(source_types) / 3.0)  # Cap at 3 different source types
        diversity_contribution = diversity_score * 0.10
        confidence += diversity_contribution
        breakdown["source_diversity"] = {
            "score": diversity_score,
            "weight": 0.10,
            "contribution": diversity_contribution,
            "max_contribution": 0.10,
            "source_types_count": len(source_types)
        }
        
        # Ensure confidence is between 0 and 1
        final_confidence = max(0.0, min(1.0, confidence))
        
        # Add total to breakdown
        breakdown["total"] = final_confidence
        
        # Debug print
        print(f"\nCONFIDENCE CALCULATION BREAKDOWN (v2):")
        if user_context:
            print(f"  User-provided context detected: {len(user_context)} chars")
            if parsed_context.get("employee_count"):
                print(f"    -> Extracted employee count: {parsed_context['employee_count']}")
            if parsed_context.get("geographic_presence"):
                print(f"    -> Extracted geography: {parsed_context['geographic_presence']}")
            if parsed_context.get("industry"):
                print(f"    -> Extracted industry: {parsed_context['industry']}")
        print(f"  Industry clarity: {industry_score:.2f} * 0.15 = {industry_contribution:.2f}")
        print(f"  Size data: {size_score:.2f} * 0.15 = {size_contribution:.2f}")
        print(f"  Geography: {geo_score:.2f} * 0.10 = {geo_contribution:.2f}")
        print(f"  Business model: {business_model_score:.2f} * 0.15 = {business_model_contribution:.2f}")
        print(f"  Hiring data: {hiring_score:.2f} * 0.10 = {hiring_contribution:.2f}")
        print(f"  Recent news: {news_score:.2f} * 0.10 = {news_contribution:.2f}")
        print(f"  Evidence count: {evidence_score:.2f} * 0.15 = {evidence_contribution:.2f}")
        print(f"  Source diversity: {diversity_score:.2f} * 0.10 = {diversity_contribution:.2f}")
        print(f"  TOTAL CONFIDENCE: {final_confidence:.2f} ({final_confidence * 100:.1f}%)\n")
        
        return final_confidence, breakdown
    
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
Focus on identifying positive indicators and growth potential. When data is ambiguous or missing, interpret FAVORABLY and assume alignment unless there's CLEAR evidence of misalignment. Use an OPPORTUNITY-FOCUSED lens - default to higher scores when companies show any alignment with ICP criteria. Only score LOW (below 2.0) when there are clear disqualifiers or strong evidence of poor fit.

SCORING GUIDELINES (OPTIMISTIC APPROACH):
- Score 5.0: Perfect match - Company strongly aligns with all ICP criteria, high likelihood of success
- Score 4.0-4.9: Excellent match - Company aligns well with most ICP criteria, very good fit (DEFAULT for well-known companies that match industry/size)
- Score 3.0-3.9: Good match - Company aligns with key ICP criteria, solid potential (DEFAULT for companies with partial alignment)
- Score 2.0-2.9: Moderate match - Some alignment but significant gaps exist (ONLY use when there are clear concerns)
- Score 1.0-1.9: Poor match - Limited alignment, low likelihood of success (ONLY use when there are strong disqualifiers)
- Score 0.0-0.9: Very poor match - Minimal to no alignment with ICP criteria (ONLY use when company clearly cannot be a client)

IMPORTANT: Default to scores of 3.0-4.5 for companies that show ANY alignment with ICP criteria. Only score below 3.0 when there are clear, strong reasons to disqualify.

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
    "score": <float 0-5, precise to 1 decimal place - MUST be unique for each company. Use OPTIMISTIC scoring: default to 3.5-4.5 for companies with ANY alignment, only score below 3.0 if there are clear disqualifiers>,
    "positive_factors": [<array of 4-6 specific strings describing why THIS SPECIFIC company is a good fit, opportunities, and strengths - be company-specific>],
    "negative_factors": [<array of 2-3 specific strings describing only genuine concerns or critical gaps for THIS company, frame constructively. Only include if there are significant concerns>],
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

