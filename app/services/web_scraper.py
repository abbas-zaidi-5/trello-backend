"""
Web scraping service for extracting company information from websites.
Implements light scraping for seller companies and deep scraping for prospect companies.
"""
import re
import time
from typing import Dict, Optional, List, Any
from urllib.parse import urljoin, urlparse, urlunparse
import requests
from bs4 import BeautifulSoup
import logging
from urllib.robotparser import RobotFileParser

logger = logging.getLogger(__name__)

class WebScraper:
    """Service for scraping company information from websites."""
    
    # Common page paths to try
    COMMON_PATHS = {
        'about': ['/about', '/about-us', '/company', '/who-we-are', '/our-story'],
        'products': ['/products', '/solutions', '/services', '/what-we-do', '/offerings'],
        'careers': ['/careers', '/jobs', '/join-us', '/we-are-hiring'],
        'blog': ['/blog', '/news', '/insights', '/articles', '/resources'],
        'press': ['/press', '/press-releases', '/newsroom', '/media'],
        'contact': ['/contact', '/contact-us', '/get-in-touch']
    }
    
    def __init__(self, timeout: int = 3, max_retries: int = 1):
        """
        Initialize the web scraper.
        
        Args:
            timeout: Request timeout in seconds
            max_retries: Maximum number of retry attempts
        """
        self.timeout = timeout
        self.max_retries = max_retries
        self.session = requests.Session()
        # Set a user agent to avoid being blocked
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36',
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
            'Accept-Language': 'en-US,en;q=0.5',
            'Accept-Encoding': 'gzip, deflate',
            'Connection': 'keep-alive',
        })
        self._robots_cache = {}
    
    def scrape_company_info(
        self, 
        company_name: str, 
        website_url: Optional[str] = None,
        deep_scrape: bool = False
    ) -> Dict[str, Any]:
        """
        Scrape company information from the web.
        
        Args:
            company_name: Name of the company to scrape
            website_url: Optional website URL to scrape directly
            deep_scrape: If True, performs deep scraping (multiple pages). 
                        If False, performs light scraping (homepage only).
            
        Returns:
            Dictionary containing scraped company information in normalized format
        """
        if not company_name:
            return {
                "firmographics": {},
                "industry": None,
                "business_model": None,
                "operations": {},
                "growth_signals": [],
                "tech_signals": [],
                "evidence": [],
                "unknowns": []
            }
        
        # Initialize normalized intelligence structure
        intelligence = {
            "firmographics": {"company_name": company_name},
            "industry": None,
            "business_model": None,
            "operations": {},
            "growth_signals": [],
            "tech_signals": [],
            "evidence": [],
            "unknowns": []
        }
        
        if website_url:
            # Normalize URL
            base_url = self._normalize_url(website_url)
            intelligence["firmographics"]["website"] = base_url
            
            # Check robots.txt
            if not self._can_fetch(base_url):
                logger.warning(f"robots.txt disallows scraping for {base_url}")
                intelligence["evidence"].append({
                "type": "robots_txt",
                "source": base_url,
                "data": "Scraping disallowed by robots.txt"
            })
                return intelligence
            
            if deep_scrape:
                # Deep scraping: multiple pages
                intelligence = self._deep_scrape_website(base_url, intelligence, company_name)
            else:
                # Light scraping: homepage only
                intelligence = self._light_scrape_website(base_url, intelligence)
        else:
            # No website URL, try to find company info via search
            intelligence["unknowns"].append("Company website URL")
        
        return intelligence
    
    def _light_scrape_website(self, url: str, intelligence: Dict[str, Any]) -> Dict[str, Any]:
        """
        Light scraping: homepage only.
        Used for seller company data collection.
        
        Args:
            url: Base URL to scrape
            intelligence: Intelligence dictionary to populate
            
        Returns:
            Updated intelligence dictionary
        """
        try:
            page_data = self._scrape_page(url, "homepage")
            if page_data:
                content = page_data.get("content", "")
                if content:
                    intelligence["evidence"].append({
                        "type": "website_homepage",
                        "source": url,
                        "data": content[:1000]  # First 1000 chars as evidence
                    })
                    
                    # Extract basic info from homepage
                    self._extract_basic_info(content, url, intelligence)
        except Exception as e:
            logger.warning(f"Light scraping failed for {url}: {str(e)}")
        
        return intelligence
    
    def _deep_scrape_website(self, base_url: str, intelligence: Dict[str, Any], company_name: str) -> Dict[str, Any]:
        """
        Deep scraping: multiple pages (about, products, careers, blog, press).
        Used for prospect company data collection.
        
        Args:
            base_url: Base URL to scrape
            intelligence: Intelligence dictionary to populate
            company_name: Company name for context
            
        Returns:
            Updated intelligence dictionary
        """
        scraped_pages = []
        
        # Scrape homepage first
        try:
            homepage_data = self._scrape_page(base_url, "homepage")
            if homepage_data:
                scraped_pages.append(homepage_data)
                content = homepage_data.get("content", "")
                if content:
                    intelligence["evidence"].append({
                        "type": "website_homepage",
                        "source": base_url,
                        "data": content[:1000]
                    })
                    self._extract_basic_info(content, base_url, intelligence)
        except Exception as e:
            logger.debug(f"Homepage scraping failed: {str(e)}")
        
        # Scrape additional pages
        pages_to_scrape = [
            ('about', 'about'),
            ('products', 'products'),
            ('careers', 'careers'),
            ('blog', 'blog'),
            ('press', 'press')
        ]
        
        for page_type, page_name in pages_to_scrape:
            if len(scraped_pages) >= 8:  # Limit total pages scraped
                break
            
            paths = self.COMMON_PATHS.get(page_type, [])
            for path in paths:
                page_url = urljoin(base_url, path)
                try:
                    page_data = self._scrape_page(page_url, page_name)
                    if page_data and page_data.get("content"):
                        scraped_pages.append(page_data)
                        content = page_data["content"]
                        
                        # Add evidence
                        intelligence["evidence"].append({
                            "type": f"website_{page_name}",
                            "source": page_url,
                            "data": content[:1000]
                        })
                        
                        # Extract page-specific information
                        if page_type == 'careers':
                            self._extract_careers_info(content, page_url, intelligence)
                        elif page_type == 'products':
                            self._extract_products_info(content, page_url, intelligence)
                        elif page_type == 'about':
                            self._extract_about_info(content, page_url, intelligence)
                        elif page_type == 'blog':
                            self._extract_blog_info(content, page_url, intelligence)
                        elif page_type == 'press':
                            self._extract_press_info(content, page_url, intelligence)
                        
                        break  # Found the page, move to next type
                except Exception as e:
                    logger.debug(f"Failed to scrape {page_url}: {str(e)}")
                    continue
        
        # Combine all scraped content for AI extraction
        all_content = "\n\n".join([p.get("content", "") for p in scraped_pages if p.get("content")])
        if all_content:
            # Extract structured data from combined content
            self._extract_structured_data(all_content, intelligence)
        
        return intelligence
    
    def _scrape_page(self, url: str, page_type: str = "unknown") -> Optional[Dict[str, Any]]:
        """
        Scrape a single page.
        
        Args:
            url: URL to scrape
            page_type: Type of page (for logging)
            
        Returns:
            Dictionary with content and metadata, or None if failed
        """
        try:
            response = self._make_request(url)
            if not response:
                return None
            
            soup = BeautifulSoup(response.text, 'html.parser')
            
            # Remove script, style, nav, footer, header
            for element in soup(["script", "style", "nav", "footer", "header", "aside"]):
                element.decompose()
            
            # Extract main content
            content_parts = []
            
            # Try semantic HTML5 elements first
            main_content = (soup.find('main') or 
                          soup.find('article') or 
                          soup.find('div', class_=re.compile(r'content|main|body|article', re.I)) or
                          soup.find('section'))
            
            if main_content:
                content_parts.append(main_content.get_text(separator=' ', strip=True))
            else:
                # Fallback: get body text
                body = soup.find('body')
                if body:
                    content_parts.append(body.get_text(separator=' ', strip=True))
            
            # Extract metadata
            metadata = self._extract_metadata(soup, url)
            
            # Clean content
            content = ' '.join(content_parts)
            content = self._clean_text(content)
            
            # Limit content length per page (15000 chars to allow for multiple pages)
            content = content[:15000]
            
            return {
                "content": content,
                "metadata": metadata,
                "url": url,
                "page_type": page_type
            }
            
        except Exception as e:
            logger.debug(f"Error scraping page {url}: {str(e)}")
            return None
    
    def _extract_basic_info(self, content: str, source_url: str, intelligence: Dict[str, Any]):
        """Extract basic company information from content."""
        # Extract employee count mentions
        employee_patterns = [
            r'(\d+)\s*(?:employees|staff|people|team members)',
            r'team of\s*(\d+)',
            r'over\s*(\d+)\s*employees',
            r'(\d+)\+?\s*employees'
        ]
        for pattern in employee_patterns:
            matches = re.findall(pattern, content, re.IGNORECASE)
            if matches:
                try:
                    count = int(matches[0])
                    if count > 0:
                        intelligence["firmographics"]["employee_count"] = count
                        intelligence["evidence"].append({
                            "type": "employee_count",
                            "source": source_url,
                            "data": f"Found employee count: {count}"
                        })
                        break
                except ValueError:
                    continue
        
        # Extract location mentions
        location_patterns = [
            r'based in\s+([A-Z][a-zA-Z\s,]+)',
            r'headquartered in\s+([A-Z][a-zA-Z\s,]+)',
            r'located in\s+([A-Z][a-zA-Z\s,]+)'
        ]
        for pattern in location_patterns:
            matches = re.findall(pattern, content, re.IGNORECASE)
            if matches:
                location = matches[0].strip()
                if location and len(location) < 100:
                    if "geographic_presence" not in intelligence["firmographics"]:
                        intelligence["firmographics"]["geographic_presence"] = []
                    if location not in intelligence["firmographics"]["geographic_presence"]:
                        intelligence["firmographics"]["geographic_presence"].append(location)
    
    def _extract_careers_info(self, content: str, source_url: str, intelligence: Dict[str, Any]):
        """Extract growth signals from careers/jobs page."""
        # Count job postings
        job_keywords = ['job', 'position', 'opening', 'role', 'hiring', 'career']
        job_count = sum(1 for keyword in job_keywords if keyword.lower() in content.lower())
        
        if job_count > 5:
            intelligence["growth_signals"].append({
                "type": "hiring",
                "source": source_url,
                "data": f"Active hiring detected ({job_count} job-related mentions)",
                "signal": "high"
            })
        
        # Look for specific role types that indicate growth
        growth_roles = ['engineer', 'developer', 'sales', 'marketing', 'product manager']
        found_roles = [role for role in growth_roles if role.lower() in content.lower()]
        if found_roles:
            intelligence["growth_signals"].append({
                "type": "role_expansion",
                "source": source_url,
                "data": f"Hiring for: {', '.join(found_roles)}",
                "signal": "medium"
            })
    
    def _extract_products_info(self, content: str, source_url: str, intelligence: Dict[str, Any]):
        """Extract product/service information."""
        if not intelligence["operations"].get("products_services"):
            intelligence["operations"]["products_services"] = []
        
        # Extract product/service mentions (basic extraction)
        # This will be enhanced by AI extraction later
        intelligence["evidence"].append({
            "type": "products_page",
            "source": source_url,
            "data": "Products/services information available"
        })
    
    def _extract_about_info(self, content: str, source_url: str, intelligence: Dict[str, Any]):
        """Extract company information from about page."""
        # About pages typically contain business model, industry info
        # This will be enhanced by AI extraction
        intelligence["evidence"].append({
            "type": "about_page",
            "source": source_url,
            "data": "Company background information available"
        })
    
    def _extract_blog_info(self, content: str, source_url: str, intelligence: Dict[str, Any]):
        """Extract tech signals from blog."""
        tech_keywords = ['api', 'cloud', 'saas', 'platform', 'integration', 'automation', 'ai', 'machine learning']
        found_tech = [kw for kw in tech_keywords if kw.lower() in content.lower()]
        if found_tech:
            intelligence["tech_signals"].append({
                "type": "tech_mentions",
                "source": source_url,
                "data": f"Tech keywords found: {', '.join(found_tech[:5])}",
                "signal": "medium"
            })
    
    def _extract_press_info(self, content: str, source_url: str, intelligence: Dict[str, Any]):
        """Extract growth signals from press/news page."""
        growth_keywords = ['funding', 'raised', 'investment', 'expansion', 'growth', 'acquisition', 'partnership']
        found_growth = [kw for kw in growth_keywords if kw.lower() in content.lower()]
        if found_growth:
            intelligence["growth_signals"].append({
                "type": "press_activity",
                "source": source_url,
                "data": f"Growth-related keywords: {', '.join(found_growth[:5])}",
                "signal": "medium"
            })
    
    def _extract_structured_data(self, content: str, intelligence: Dict[str, Any]):
        """
        Extract structured data from combined content.
        This is a basic extraction - AI will do more detailed extraction later.
        """
        # Industry mentions
        common_industries = [
            'technology', 'software', 'healthcare', 'finance', 'retail', 
            'manufacturing', 'education', 'consulting', 'marketing', 'sales'
        ]
        found_industries = [ind for ind in common_industries if ind.lower() in content.lower()]
        if found_industries and not intelligence["industry"]:
            intelligence["industry"] = list(set(found_industries[:3]))
    
    def _extract_metadata(self, soup: BeautifulSoup, url: str) -> Dict[str, Any]:
        """Extract metadata from HTML."""
        metadata = {
            "source_url": url,
            "title": None,
            "description": None,
            "keywords": []
        }
        
        # Extract title
        title_tag = soup.find('title')
        if title_tag:
            metadata["title"] = title_tag.get_text(strip=True)
        
        # Extract meta description
        meta_desc = soup.find('meta', attrs={'name': 'description'})
        if meta_desc:
            metadata["description"] = meta_desc.get('content', '').strip()
        
        # Extract meta keywords
        meta_keywords = soup.find('meta', attrs={'name': 'keywords'})
        if meta_keywords:
            keywords = meta_keywords.get('content', '').strip()
            metadata["keywords"] = [k.strip() for k in keywords.split(',') if k.strip()]
        
        # Extract Open Graph data
        og_title = soup.find('meta', property='og:title')
        if og_title:
            metadata["title"] = og_title.get('content', '').strip()
        
        og_desc = soup.find('meta', property='og:description')
        if og_desc:
            metadata["description"] = og_desc.get('content', '').strip()
        
        return metadata
    
    def _can_fetch(self, url: str) -> bool:
        """
        Check if we can fetch a URL according to robots.txt.
        
        Args:
            url: URL to check
            
        Returns:
            True if allowed, False if disallowed
        """
        try:
            parsed = urlparse(url)
            robots_url = f"{parsed.scheme}://{parsed.netloc}/robots.txt"
            
            # Check cache
            if robots_url in self._robots_cache:
                rp = self._robots_cache[robots_url]
            else:
                rp = RobotFileParser()
                rp.set_url(robots_url)
                try:
                    rp.read()
                    self._robots_cache[robots_url] = rp
                except Exception:
                    # If robots.txt can't be read, assume allowed
                    return True
            
            return rp.can_fetch(self.session.headers.get('User-Agent', '*'), url)
        except Exception:
            # If check fails, assume allowed (fail open)
            return True
    
    def _normalize_url(self, url: str) -> str:
        """Normalize URL to base form."""
        if not url:
            return ""
        if not url.startswith(('http://', 'https://')):
            url = 'https://' + url
        parsed = urlparse(url)
        # Return base URL without path
        return f"{parsed.scheme}://{parsed.netloc}"
    
    def _make_request(self, url: str) -> Optional[requests.Response]:
        """Make HTTP request with retries."""
        for attempt in range(self.max_retries + 1):
            try:
                response = self.session.get(url, timeout=self.timeout, allow_redirects=True)
                if response.status_code == 200:
                    return response
                elif response.status_code in [403, 404]:
                    return None
                else:
                    if attempt < self.max_retries:
                        time.sleep(0.5)
                        continue
                    return None
            except (requests.exceptions.Timeout, requests.exceptions.RequestException) as e:
                if attempt < self.max_retries:
                    time.sleep(0.5)
                    continue
                return None
        return None
    
    def _clean_text(self, text: str) -> str:
        """Clean and normalize text content."""
        if not text:
            return ""
        # Remove extra whitespace
        text = re.sub(r'\s+', ' ', text)
        # Remove special characters but keep basic punctuation
        text = re.sub(r'[^\w\s\.\,\!\?\;\:\-\(\)]', '', text)
        return text.strip()
    
    def close(self):
        """Close the session."""
        self.session.close()
