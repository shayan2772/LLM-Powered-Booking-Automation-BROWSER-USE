"""
LLM Agent Controller for Booking Decisions
Uses browser-use with OpenAI/Claude for intelligent decision making
"""

import os
import logging
import json
import re
import asyncio
from typing import Dict, Any, Optional, Tuple
from browser_use import Agent, Controller, ActionResult
from langchain_openai import ChatOpenAI
from langchain_anthropic import ChatAnthropic
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)

class BookingLLMAgent:
    """LLM-powered agent for making booking decisions using browser-use"""
    
    def __init__(self):
        self.openai_client = None
        self.anthropic_client = None
        self._setup_llm_clients()
    
    def _setup_llm_clients(self):
        """Initialize LLM clients"""
        try:
            # Setup OpenAI client
            if os.getenv("OPENAI_API_KEY"):
                self.openai_client = ChatOpenAI(
                    model="gpt-4o",
                    temperature=0.1,
                    api_key=os.getenv("OPENAI_API_KEY")
                )
                logger.info("OpenAI client initialized")
            
            # Setup Anthropic client  
            if os.getenv("ANTHROPIC_API_KEY"):
                self.anthropic_client = ChatAnthropic(
                    model="claude-3-sonnet-20240229",
                    temperature=0.1,
                    api_key=os.getenv("ANTHROPIC_API_KEY")
                )
                logger.info("Anthropic client initialized")
                
            if not self.openai_client and not self.anthropic_client:
                raise ValueError("No LLM API keys found. Please set OPENAI_API_KEY or ANTHROPIC_API_KEY")
                
        except Exception as e:
            logger.error(f"Error setting up LLM clients: {str(e)}")
            raise
    
    def _get_primary_llm(self):
        """Get the primary LLM client to use"""
        # Prefer OpenAI for now, fallback to Anthropic
        return self.openai_client if self.openai_client else self.anthropic_client
    
    def _extract_urls_from_message(self, message: str) -> list:
        """Extract URLs from user message using regex"""
        # Enhanced URL regex pattern
        url_pattern = r'https?://(?:[-\w.])+(?:[:\d]+)?(?:/(?:[\w/_.])*)?(?:\?(?:[\w&=%.-])*)?(?:#(?:[\w.-])*)?'
        
        # Also check for common booking site patterns
        booking_patterns = [
            r'\b(?:www\.)?calendly\.com/[\w/-]+',
            r'\b(?:www\.)?acuityscheduling\.com/[\w/-]+',
            r'\b(?:www\.)?booksy\.com/[\w/-]+',
            r'\b(?:www\.)?squareup\.com/[\w/-]+',
            r'\b(?:www\.)?schedulicity\.com/[\w/-]+',
            r'\b(?:www\.)?setmore\.com/[\w/-]+',
            r'\b(?:www\.)?appointmentplus\.com/[\w/-]+',
        ]
        
        urls = []
        
        # Extract standard URLs
        urls.extend(re.findall(url_pattern, message, re.IGNORECASE))
        
        # Extract booking site patterns and add https:// if missing
        for pattern in booking_patterns:
            matches = re.findall(pattern, message, re.IGNORECASE)
            for match in matches:
                if not match.startswith(('http://', 'https://')):
                    match = f"https://{match}"
                urls.append(match)
        
        # Remove duplicates while preserving order
        seen = set()
        unique_urls = []
        for url in urls:
            if url not in seen:
                seen.add(url)
                unique_urls.append(url)
        
        return unique_urls

    async def analyze_booking_request(self, user_message: str, context: dict, current_url: str = None) -> Dict[str, Any]:
        """
        Analyze user booking request and extract structured data including URLs
        """
        try:
            llm = self._get_primary_llm()
            
            # Extract URLs from the message
            extracted_urls = self._extract_urls_from_message(user_message)
            
            # Create analysis prompt
            analysis_prompt = f"""
You are a booking assistant analyzing a customer's booking request. 

Customer message: "{user_message}"
Current context: {json.dumps(context, default=str)}
Current URL: {current_url or "Not available"}
Extracted URLs: {extracted_urls}

Extract the following information from the customer's message:
1. Service type (haircut, appointment, etc.)
2. Preferred date and time
3. Customer preferences or special requests
4. Booking step (service_selection, date_time_selection, confirmation, etc.)
5. Confidence level (0-1) in the extracted information
6. If user mentioned a new booking site URL, they want to switch to that site
7. Intent type: "book", "navigate", "inquiry", or "book_on_site"

Respond ONLY with valid JSON in this exact format:
{{
    "service": "extracted service or null",
    "date": "extracted date or null", 
    "time": "extracted time or null",
    "preferences": "any special requests or null",
    "booking_step": "current step in booking flow",
    "confidence": 0.8,
    "intent": "book|navigate|inquiry|book_on_site",
    "extracted_urls": {json.dumps(extracted_urls)},
    "wants_site_change": {len(extracted_urls) > 0},
    "missing_info": []
}}
"""
            
            # Get analysis from LLM
            response = await llm.ainvoke(analysis_prompt)
            content = response.content.strip()
            
            # Clean up markdown code blocks if present
            if content.startswith('```json'):
                content = content.replace('```json', '').replace('```', '').strip()
            elif content.startswith('```'):
                content = content.replace('```', '').strip()
            
            # Try to parse JSON, with fallback handling
            try:
                result = json.loads(content)
                # Ensure extracted URLs are included
                result["extracted_urls"] = extracted_urls
                result["wants_site_change"] = len(extracted_urls) > 0
            except json.JSONDecodeError:
                logger.warning(f"Failed to parse JSON response: {content}")
                # Fallback response
                result = {
                    "service": None,
                    "date": None,
                    "time": None,
                    "preferences": None,
                    "booking_step": "information_gathering",
                    "confidence": 0.5,
                    "intent": "navigate" if extracted_urls else "inquiry",
                    "extracted_urls": extracted_urls,
                    "wants_site_change": len(extracted_urls) > 0,
                    "missing_info": ["json_parse_error"]
                }
            
            logger.info(f"Booking analysis result: {result}")
            return result
            
        except Exception as e:
            logger.error(f"Error analyzing booking request: {str(e)}")
            return {
                "service": None,
                "date": None,
                "time": None,
                "preferences": None,
                "booking_step": "unknown",
                "confidence": 0.0,
                "intent": "inquiry",
                "extracted_urls": [],
                "wants_site_change": False,
                "missing_info": ["analysis_failed"],
                "error": str(e)
            }
    
    async def decide_next_action(self, browser, user_message: str, context: dict, dom_info: str = None) -> Tuple[str, Dict[str, Any]]:
        """
        Use browser-use agent to decide the next action based on current DOM and user intent
        """
        try:
            llm = self._get_primary_llm()
            
            # First, get the current page content to understand what's available
            page_content = await self._get_page_content(browser)
            logger.info(f"Extracted page content: {page_content}")
            
            # Analyze what's available on the page
            page_analysis = await self._analyze_page_content(page_content, user_message, context)
            logger.info(f"Page analysis result: {page_analysis}")
            
            # Determine if we should take action or ask questions
            booking_analysis = context.get("booking_analysis", {})
            intent = booking_analysis.get("intent", "inquiry")
            user_selected_service = booking_analysis.get("service")
            
            # Check if user has selected a specific service that's available on the page
            available_services = page_analysis.get("available_services", [])
            should_perform_action = False
            
            if user_selected_service and available_services:
                # Check if user's selection matches any available service
                user_service_lower = user_selected_service.lower()
                for service in available_services:
                    if user_service_lower in service.lower() or service.lower() in user_service_lower:
                        should_perform_action = True
                        break
            
            # If user made a specific selection, perform the action
            if should_perform_action and user_selected_service:
                logger.info(f"User selected service '{user_selected_service}', performing browser action")
                
                # Get the current page directly
                page = await browser.get_current_page()
                if not page:
                    page = await browser.new_page()
                
                # Perform the click action directly using Playwright
                click_success = False
                click_result = ""
                
                try:
                    # Find and click the service element using various strategies
                    selectors_to_try = [
                        f"text='{user_selected_service}'",
                        f"[aria-label*='{user_selected_service}']",
                        f"button:has-text('{user_selected_service}')",
                        f"a:has-text('{user_selected_service}')",
                        f"div:has-text('{user_selected_service}')",
                        f"*:has-text('{user_selected_service}')"
                    ]
                    
                    for selector in selectors_to_try:
                        try:
                            # Try to find the element
                            element = await page.query_selector(selector)
                            if element and await element.is_visible():
                                await element.click()
                                click_success = True
                                click_result = f"Successfully clicked service element with selector: {selector}"
                                logger.info(click_result)
                                break
                        except Exception as e:
                            logger.debug(f"Selector {selector} failed: {str(e)}")
                            continue
                    
                    if not click_success:
                        click_result = f"Could not find clickable element for {user_selected_service}"
                        logger.warning(click_result)
                
                except Exception as e:
                    click_result = f"Error clicking service {user_selected_service}: {str(e)}"
                    logger.error(click_result)
                
                # Wait a moment for the page to update
                await asyncio.sleep(2)
                
                # Re-analyze the page to get updated content after the click
                if click_success:
                    try:
                        updated_page_content = await self._get_page_content(browser)
                        updated_page_analysis = await self._analyze_page_content(updated_page_content, user_message, context)
                        
                        # Generate response based on the updated page content
                        response_message = await self._generate_service_selection_response(
                            user_selected_service, updated_page_analysis, context
                        )
                        
                        action_result = {
                            "type": "browser_action",
                            "description": f"Selected service: {user_selected_service}",
                            "success": click_success,
                            "page_analysis": updated_page_analysis,  # Use updated analysis
                            "action_performed": click_result
                        }
                        
                    except Exception as e:
                        logger.error(f"Error analyzing updated page: {str(e)}")
                        # Fallback to original response
                        response_message = f"Perfect! I've selected '{user_selected_service}' for you. Let me check what's next..."
                        action_result = {
                            "type": "browser_action",
                            "description": f"Selected service: {user_selected_service}",
                            "success": click_success,
                            "page_analysis": page_analysis,
                            "action_performed": click_result
                        }
                else:
                    # Click failed
                    response_message = f"I can see '{user_selected_service}' on the page, but had trouble clicking on it. Let me try a different approach..."
                    action_result = {
                        "type": "browser_action",
                        "description": f"Selected service: {user_selected_service}",
                        "success": click_success,
                        "page_analysis": page_analysis,
                        "action_performed": click_result
                    }
                
                logger.info(f"Direct browser action result: {click_result}")
                return response_message, action_result
            
            # If the user just navigated to a site or needs guidance, ask questions first
            elif (intent == "navigate" or intent == "inquiry" or 
                not booking_analysis.get("service") or 
                not booking_analysis.get("date") or 
                not booking_analysis.get("time")):
                
                # Generate questions based on page content
                response_message = await self._generate_guidance_questions(
                    page_analysis, user_message, context
                )
                
                return response_message, {
                    "type": "ask_question",
                    "description": "Asking for more information based on available options",
                    "page_analysis": page_analysis,
                    "success": True
                }
            
            # User has provided enough info but no specific service selection, try gentle automation
            else:
                # Get the current page directly for gentle interactions
                page = await browser.get_current_page()
                if not page:
                    page = await browser.new_page()
                
                # Try to help with general navigation without using full Agent
                action_taken = False
                action_description = ""
                
                try:
                    # Look for obvious next steps based on page content
                    if "next" in str(page_analysis).lower() or "continue" in str(page_analysis).lower():
                        # Try to find and click next/continue buttons
                        next_selectors = [
                            'button:has-text("Next")',
                            'button:has-text("Continue")',
                            'button:has-text("Proceed")',
                            'input[type="submit"]'
                        ]
                        
                        for selector in next_selectors:
                            try:
                                element = await page.query_selector(selector)
                                if element and await element.is_visible():
                                    await element.click()
                                    action_taken = True
                                    action_description = f"Clicked {selector} to proceed"
                                    break
                            except Exception:
                                continue
                    
                    if not action_taken:
                        action_description = "Analyzed page but no obvious action needed - providing guidance"
                
                except Exception as e:
                    action_description = f"Error during gentle automation: {str(e)}"
                    logger.error(action_description)
                
                action_result = {
                    "type": "gentle_automation" if action_taken else "guidance",
                    "description": action_description,
                    "success": action_taken,
                    "page_analysis": page_analysis
                }
                
                # Generate a follow-up response
                if action_taken:
                    response_message = await self._generate_action_response(action_description, context)
                else:
                    response_message = await self._generate_guidance_questions(page_analysis, user_message, context)
                
                logger.info(f"Gentle automation result: {action_description}")
                return response_message, action_result
            
        except Exception as e:
            logger.error(f"Error deciding next action: {str(e)}")
            
            # Try to get page content for guidance even if action failed
            try:
                page_content = await self._get_page_content(browser)
                page_analysis = await self._analyze_page_content(page_content, user_message, context)
                guidance_message = await self._generate_guidance_questions(page_analysis, user_message, context)
                
                return guidance_message, {
                    "type": "guidance",
                    "description": "Providing guidance based on page content",
                    "page_analysis": page_analysis,
                    "success": True
                }
            except:
                error_message = "I can see the booking site is loaded. What type of service would you like to book?"
                
                return error_message, {
                    "type": "error",
                    "description": str(e),
                    "success": False
                }

    async def _get_page_content(self, browser) -> dict:
        """Extract relevant content from the current page using browser-use API"""
        try:
            # Get the current page using browser-use API
            page = await browser.get_current_page()
            if not page:
                return {"error": "No page available", "success": False}
            
            # Get basic page information
            title = await page.title()
            url = page.url
            
            # Get page content using browser-use's optimized methods
            # Browser-use automatically extracts relevant content for the LLM
            try:
                # Use Playwright's content extraction since browser-use wraps Playwright
                # Get visible text from the page
                visible_text = await page.evaluate("""
                    () => {
                        // Get all visible text from the page
                        const walker = document.createTreeWalker(
                            document.body,
                            NodeFilter.SHOW_TEXT,
                            {
                                acceptNode: function(node) {
                                    // Skip if parent is hidden
                                    const parent = node.parentElement;
                                    if (!parent) return NodeFilter.FILTER_REJECT;
                                    
                                    const style = window.getComputedStyle(parent);
                                    if (style.display === 'none' || 
                                        style.visibility === 'hidden' || 
                                        style.opacity === '0') {
                                        return NodeFilter.FILTER_REJECT;
                                    }
                                    
                                    return NodeFilter.FILTER_ACCEPT;
                                }
                            }
                        );
                        
                        let texts = [];
                        let node;
                        while (node = walker.nextNode()) {
                            const text = node.textContent.trim();
                            if (text.length > 2 && text.length < 300) {
                                texts.push(text);
                            }
                        }
                        
                        return texts.slice(0, 100); // Limit to first 100 text nodes
                    }
                """)
                
                # Get structured elements that are typically important for booking sites
                structured_content = await page.evaluate("""
                    () => {
                        const content = {
                            headings: [],
                            buttons: [],
                            forms: [],
                            links: [],
                            services: [],
                            timeSlots: [],
                            prices: []
                        };
                        
                        // Get headings
                        document.querySelectorAll('h1, h2, h3, h4, h5, h6').forEach(el => {
                            const text = el.textContent.trim();
                            if (text.length > 0) content.headings.push(text);
                        });
                        
                        // Get buttons
                        document.querySelectorAll('button, input[type="submit"], .btn, [role="button"]').forEach(el => {
                            const text = el.textContent || el.value || el.getAttribute('aria-label') || '';
                            if (text.trim().length > 0) content.buttons.push(text.trim());
                        });
                        
                        // Get form fields
                        document.querySelectorAll('input, select, textarea').forEach(el => {
                            const label = el.getAttribute('placeholder') || 
                                         el.getAttribute('aria-label') || 
                                         el.getAttribute('name') || '';
                            if (label.length > 0) content.forms.push(label);
                        });
                        
                        // Get links
                        document.querySelectorAll('a[href]').forEach(el => {
                            const text = el.textContent.trim();
                            if (text.length > 0 && text.length < 100) content.links.push(text);
                        });
                        
                        // Look for service-related content
                        document.querySelectorAll('.service, .services, [class*="service"], [class*="appointment"]').forEach(el => {
                            const text = el.textContent.trim();
                            if (text.length > 0 && text.length < 200) content.services.push(text);
                        });
                        
                        // Look for time-related content
                        document.querySelectorAll('.time, .times, [class*="time"], [class*="slot"], [class*="calendar"]').forEach(el => {
                            const text = el.textContent.trim();
                            if (text.length > 0 && text.length < 100) content.timeSlots.push(text);
                        });
                        
                        // Look for pricing content
                        document.querySelectorAll('.price, .cost, [class*="price"], [class*="cost"]').forEach(el => {
                            const text = el.textContent.trim();
                            if (text.length > 0 && text.length < 100) content.prices.push(text);
                        });
                        
                        return content;
                    }
                """)
                
            except Exception as e:
                logger.warning(f"Error extracting page content: {str(e)}")
                visible_text = []
                structured_content = {}
            
            return {
                "title": title,
                "url": url,
                "visible_text": visible_text[:50],  # Limit to first 50 items
                "structured_content": structured_content,
                "success": True
            }
            
        except Exception as e:
            logger.error(f"Error getting page content: {str(e)}")
            return {"error": str(e), "success": False}

    async def _analyze_page_content(self, page_content: dict, user_message: str, context: dict) -> dict:
        """Analyze page content to understand available options"""
        try:
            if not page_content.get("success"):
                return {"error": "Could not analyze page content"}
            
            llm = self._get_primary_llm()
            
            # Prepare content summary for LLM
            content_summary = {
                "title": page_content.get("title", "Unknown"),
                "url": page_content.get("url", "Unknown"),
                "visible_text_sample": page_content.get("visible_text", [])[:20],  # First 20 items
                "headings": page_content.get("structured_content", {}).get("headings", [])[:10],
                "buttons": page_content.get("structured_content", {}).get("buttons", [])[:10],
                "forms": page_content.get("structured_content", {}).get("forms", [])[:10],
                "services": page_content.get("structured_content", {}).get("services", [])[:5],
                "time_slots": page_content.get("structured_content", {}).get("timeSlots", [])[:10],
                "prices": page_content.get("structured_content", {}).get("prices", [])[:5]
            }
            
            analysis_prompt = f"""
Analyze this booking website page content to understand what services and options are available.

Page Title: {content_summary["title"]}
Page URL: {content_summary["url"]}
Page Headings: {content_summary["headings"]}
Available Buttons: {content_summary["buttons"]}
Form Fields: {content_summary["forms"]}
Services Found: {content_summary["services"]}
Time Slots Found: {content_summary["time_slots"]}
Prices Found: {content_summary["prices"]}
Sample Text: {content_summary["visible_text_sample"]}

User Message: "{user_message}"
Context: {json.dumps(context, default=str)}

Based on this page content, identify:
1. What types of services are available (appointments, bookings, etc.)
2. Whether there are time slots or calendar options visible
3. If there's a booking form or process available
4. What the user needs to do next to proceed with booking
5. Any specific services or options they should know about

Respond with JSON:
{{
    "available_services": ["list of services found on the page"],
    "has_calendar": true/false,
    "has_time_slots": true/false,
    "has_booking_form": true/false,
    "booking_step": "what step user is currently on",
    "next_action_needed": "what user should do next",
    "available_options": "summary of what's available on this page",
    "specific_recommendations": "specific recommendations based on page content"
}}
"""
            
            response = await llm.ainvoke(analysis_prompt)
            content = response.content.strip()
            
            # Clean up markdown code blocks if present
            if content.startswith('```json'):
                content = content.replace('```json', '').replace('```', '').strip()
            elif content.startswith('```'):
                content = content.replace('```', '').strip()
            
            try:
                result = json.loads(content)
                # Add the raw page content for debugging
                result["_debug_page_content"] = page_content
                return result
            except json.JSONDecodeError:
                logger.warning(f"Failed to parse page analysis JSON: {content}")
                # Fallback analysis based on what we extracted
                return {
                    "available_services": content_summary.get("services", ["appointments"]),
                    "has_calendar": len(content_summary.get("time_slots", [])) > 0,
                    "has_time_slots": len(content_summary.get("time_slots", [])) > 0,
                    "has_booking_form": len(content_summary.get("forms", [])) > 0,
                    "booking_step": "service_selection",
                    "next_action_needed": "select service and time",
                    "available_options": f"Found {len(content_summary.get('buttons', []))} buttons, {len(content_summary.get('services', []))} services",
                    "specific_recommendations": "Based on page content, proceed with booking steps",
                    "_debug_page_content": page_content
                }
            
        except Exception as e:
            logger.error(f"Error analyzing page content: {str(e)}")
            return {"error": str(e)}

    async def _generate_guidance_questions(self, page_analysis: dict, user_message: str, context: dict) -> str:
        """Generate relevant questions based on page content"""
        try:
            llm = self._get_primary_llm()
            
            booking_analysis = context.get("booking_analysis", {})
            
            # Extract useful information from page analysis
            available_services = page_analysis.get("available_services", [])
            available_buttons = page_analysis.get("_debug_page_content", {}).get("structured_content", {}).get("buttons", [])
            headings = page_analysis.get("_debug_page_content", {}).get("structured_content", {}).get("headings", [])
            time_slots = page_analysis.get("_debug_page_content", {}).get("structured_content", {}).get("timeSlots", [])
            
            guidance_prompt = f"""
You're a helpful booking assistant. Based on the website content and user's message, generate a helpful response.

User Message: "{user_message}"
Page Analysis: {json.dumps(page_analysis, default=str)}
Booking Analysis: {json.dumps(booking_analysis, default=str)}

Website Content Found:
- Available Services: {available_services}
- Page Headings: {headings[:5]}  
- Available Buttons: {available_buttons[:8]}
- Time Slots Found: {time_slots[:5]}
- Has Booking Form: {page_analysis.get("has_booking_form", False)}
- Has Calendar: {page_analysis.get("has_calendar", False)}

Generate a friendly response that:
1. Acknowledges what they want to book
2. Mentions specific services/options that are available on this page (be specific!)
3. Asks for the next piece of information needed (service, date, time, etc.)
4. If services are listed, mention them specifically
5. Be conversational and helpful

Examples:
- "Great! I can see this site offers [specific services found]. What type of service would you like to book?"
- "Perfect! I've loaded the booking page. I can see options for [specific services/buttons]. What would you prefer?"
- "I see available time slots for [specific times if found]. What day works best for you?"

Respond with just the message text, no JSON. Be specific about what's actually available on the page.
"""
            
            response = await llm.ainvoke(guidance_prompt)
            return response.content.strip()
            
        except Exception as e:
            logger.error(f"Error generating guidance: {str(e)}")
            
            # Fallback response based on available info
            services = page_analysis.get("available_services", [])
            if services:
                return f"Great! I can see this site offers {', '.join(services[:3])}. What type of service would you like to book?"
            else:
                headings = page_analysis.get("_debug_page_content", {}).get("structured_content", {}).get("headings", [])
                if headings:
                    return f"Perfect! I've loaded the page and can see sections for {', '.join(headings[:2])}. What type of service or appointment would you like to schedule?"
                else:
                    return "Perfect! I've loaded the booking page. What type of service or appointment would you like to schedule?"

    async def _generate_action_response(self, action_description: str, context: dict) -> str:
        """Generate a response after taking a browser action"""
        try:
            llm = self._get_primary_llm()
            
            response_prompt = f"""
You just performed an action on a booking website. Generate a brief, friendly response.

Action taken: "{action_description}"
Context: {json.dumps(context, default=str)}

Generate a response that:
1. Briefly explains what you just did
2. Indicates what's happening next or what you're looking for
3. Is conversational and reassuring

Examples:
- "I've selected that service for you. Now I'm looking for available times..."
- "Great! I've filled in your information. Let me find the next available appointment..."
- "I've clicked on that date. Looking for time slots..."

Respond with just the message text, no JSON.
"""
            
            response = await llm.ainvoke(response_prompt)
            return response.content.strip()
            
        except Exception as e:
            logger.error(f"Error generating action response: {str(e)}")
            return "I'm working on your booking request..."
    
    async def generate_response(self, user_message: str, context: dict, action_result: dict = None) -> str:
        """
        Generate a natural language response based on user message and action results
        """
        try:
            llm = self._get_primary_llm()
            
            # Get booking analysis from context
            booking_analysis = context.get("booking_analysis", {})
            
            # Handle URL navigation scenarios
            if booking_analysis.get("wants_site_change") or context.get("site_changed"):
                target_url = context.get("target_site_url") or context.get("new_site_url")
                response_prompt = f"""
You are a helpful booking assistant. The user mentioned a booking website URL and you've successfully navigated to it.

User message: "{user_message}"
Navigated to: {target_url}
Booking analysis: {json.dumps(booking_analysis, default=str)}

Generate a friendly, professional response that:
1. Confirms you've loaded the website
2. Asks how you can help with their booking
3. If they mentioned specific booking details (service, date, time), acknowledge them
4. Keep it conversational and helpful

Respond with just the message text, no JSON.
"""
            else:
                # Regular booking assistance response
                response_prompt = f"""
You are a helpful booking assistant helping a customer complete their booking.

User message: "{user_message}"
Current context: {json.dumps(context, default=str)}
Action taken: {json.dumps(action_result, default=str) if action_result else "None"}
Booking analysis: {json.dumps(booking_analysis, default=str)}

Generate a helpful response that:
1. Acknowledges their request
2. Explains what you're doing or what happened
3. Asks for any missing information needed to complete the booking
4. Keep it friendly and professional

If the action was successful, let them know progress is being made.
If you need more information, ask specific questions.

Respond with just the message text, no JSON.
"""
            
            response = await llm.ainvoke(response_prompt)
            response_text = response.content.strip()
            
            # Remove any JSON formatting if it accidentally got included
            if response_text.startswith('{') or response_text.startswith('['):
                # Try to extract just text content
                try:
                    parsed = json.loads(response_text)
                    if isinstance(parsed, dict) and 'message' in parsed:
                        response_text = parsed['message']
                    elif isinstance(parsed, dict) and 'response' in parsed:
                        response_text = parsed['response']
                except:
                    # If parsing fails, use the original response
                    pass
            
            logger.info(f"Generated response: {response_text}")
            return response_text
            
        except Exception as e:
            logger.error(f"Error generating response: {str(e)}")
            
            # Fallback responses based on context
            if context.get("site_changed") or booking_analysis.get("wants_site_change"):
                return f"Great! I've loaded the booking website. How can I help you make your appointment?"
            
            if booking_analysis.get("intent") == "book":
                return "I'm here to help you with your booking. What would you like to schedule?"
            
            return "I'm here to help you with your booking. How can I assist you today?"
    
    async def extract_booking_confirmation(self, browser, context: dict) -> Dict[str, Any]:
        """
        Extract booking confirmation details from the current page
        """
        try:
            llm = self._get_primary_llm()
            
            # Create extraction task for browser-use agent
            task_prompt = """
Look at the current page and extract any booking confirmation details such as:
- Confirmation number or ID
- Date and time of the appointment
- Service booked
- Location or provider name
- Any important next steps or instructions

Return the information in a clear, structured format.
"""
            
            # Create agent for extraction
            agent = Agent(
                task=task_prompt,
                llm=llm,
                browser=browser,
                use_vision=True
            )
            
            # Run extraction
            result = await agent.run()
            
            # Parse the confirmation details
            if hasattr(result, 'extracted_content') and result.extracted_content:
                details = result.extracted_content
            elif hasattr(result, 'output') and result.output:
                details = result.output
            else:
                details = str(result)
            
            confirmation_data = {
                "success": True,
                "details": details,
                "timestamp": context.get("timestamp"),
                "session_id": context.get("session_id")
            }
            
            logger.info(f"Extracted confirmation: {confirmation_data}")
            return confirmation_data
            
        except Exception as e:
            logger.error(f"Error extracting confirmation: {str(e)}")
            return {
                "success": False,
                "error": str(e),
                "details": "Unable to extract confirmation details"
            }

    async def _generate_service_selection_response(self, service: str, page_analysis: dict, context: dict) -> str:
        """Generate a response based on the selected service and page analysis"""
        try:
            llm = self._get_primary_llm()
            
            # Extract specific service packages from the page content
            debug_content = page_analysis.get("_debug_page_content", {})
            visible_text = debug_content.get("visible_text", [])
            services_content = debug_content.get("structured_content", {}).get("services", [])
            
            # Look for service packages with prices
            service_packages = []
            for i, text in enumerate(visible_text):
                # Look for text that contains dollar signs (prices)
                if "$" in text and any(keyword in text.lower() for keyword in ["mani", "pedi", "manicure", "pedicure", "spa", "gel", "organic"]):
                    # Try to get the service name from previous text
                    service_name = visible_text[i-1] if i > 0 else text
                    if "." in service_name and "$" not in service_name:
                        package = f"{service_name.replace('.', '')} - {text}"
                        service_packages.append(package)
                    elif "$" in text:
                        service_packages.append(text)
            
            # Also look in services content
            for service_item in services_content:
                if "$" in service_item and any(keyword in service_item.lower() for keyword in ["mani", "pedi", "manicure", "pedicure", "spa", "gel", "organic"]):
                    service_packages.append(service_item)
            
            # Remove duplicates and clean up
            service_packages = list(set(service_packages))
            service_packages = [pkg for pkg in service_packages if len(pkg.strip()) > 5]  # Filter out very short items
            
            response_prompt = f"""
You just helped a customer select '{service}' on a booking website. The page has now updated to show specific service packages.

Selected Service: {service}
Available Service Packages Found: {service_packages[:10]}  # Limit to first 10
Page Content Summary: {page_analysis.get('available_options', 'Various services available')}
Next Action Needed: {page_analysis.get('next_action_needed', 'Select a specific service package')}

Generate a helpful response that:
1. Confirms you selected {service}
2. Lists the specific service packages/options that are now available (with prices if shown)
3. Asks the customer which specific package they'd like to choose
4. Be conversational and helpful
5. If no specific packages are found, mention general next steps

Example format:
"Great! I've selected {service} for you. I can see several options available:
- [Package 1 with price]
- [Package 2 with price]
- [Package 3 with price]

Which of these would you like to book?"

Respond with just the message text, no JSON.
"""
            
            response = await llm.ainvoke(response_prompt)
            return response.content.strip()
            
        except Exception as e:
            logger.error(f"Error generating service selection response: {str(e)}")
            return f"Great! I've selected '{service}' for you. I can see the page has updated with available options. What would you like to choose next?" 