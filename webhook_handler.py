"""
Webhook Handler for GHL Voice Agent Integration
Coordinates session management, LLM decisions, and browser automation
"""

import logging
from datetime import datetime
from typing import Dict, Any, Optional
from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel, Field

from session_manager import SessionManager
from llm_agent import BookingLLMAgent

logger = logging.getLogger(__name__)

# Pydantic models for request/response
class UserData(BaseModel):
    name: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[str] = None
    date: Optional[str] = None
    time: Optional[str] = None
    service: Optional[str] = None

class Context(BaseModel):
    step: str = "initial"
    user_data: UserData = UserData()
    booking_progress: Dict[str, Any] = Field(default_factory=dict)

class GHLWebhookRequest(BaseModel):
    session_id: str
    message: str
    site_url: str
    context: Context = Context()

class DOMAction(BaseModel):
    type: str  # "click", "fill", "select", "navigate", "wait"
    selector: Optional[str] = None
    value: Optional[str] = None
    description: Optional[str] = None

class GHLWebhookResponse(BaseModel):
    message: str
    context: Context
    dom_action: Optional[DOMAction] = None
    status: str = "success"

# Create router
router = APIRouter()

# Global instances (will be injected via dependency)
session_manager: SessionManager = None
llm_agent: BookingLLMAgent = None

async def get_session_manager():
    """Dependency to get session manager"""
    global session_manager
    if not session_manager:
        session_manager = SessionManager()
    return session_manager

async def get_llm_agent():
    """Dependency to get LLM agent"""
    global llm_agent
    if not llm_agent:
        try:
            llm_agent = BookingLLMAgent()
        except Exception as e:
            logger.error(f"Failed to initialize LLM agent: {e}")
            raise HTTPException(status_code=503, detail="LLM service unavailable. Please check API keys.")
    return llm_agent

@router.post("/webhook", response_model=GHLWebhookResponse)
async def handle_ghl_webhook(
    request: GHLWebhookRequest,
    sm: SessionManager = Depends(get_session_manager),
    agent: BookingLLMAgent = Depends(get_llm_agent)
):
    """
    Main webhook endpoint for GHL voice agent requests
    """
    try:
        logger.info(f"Processing webhook for session {request.session_id}: {request.message}")
        
        # Analyze the user's booking request first to check for URLs
        initial_analysis = await agent.analyze_booking_request(
            request.message, 
            request.context.model_dump(),
            None  # No current URL yet
        )
        
        # Determine the target URL
        target_site_url = request.site_url
        if initial_analysis.get("wants_site_change") and initial_analysis.get("extracted_urls"):
            # User mentioned a new URL in their message
            target_site_url = initial_analysis["extracted_urls"][0]
            logger.info(f"User wants to navigate to new site: {target_site_url}")
        
        # Get or create browser session
        browser = await sm.get_or_create_session(request.session_id, target_site_url)
        
        # Navigate to site if needed (either original site_url or newly extracted URL)
        if target_site_url and not await _is_on_target_site(browser, target_site_url):
            navigation_success = await sm.navigate_to_site(request.session_id, target_site_url)
            if not navigation_success:
                return GHLWebhookResponse(
                    message=f"I had trouble loading the website {target_site_url}. Could you please check the URL and try again?",
                    context=request.context,
                    status="error"
                )
        
        # Get current session context
        session_context = await sm.get_session_context(request.session_id)
        
        # Merge GHL context with session context
        combined_context = {
            **session_context,
            **request.context.model_dump(),
            "timestamp": datetime.now().isoformat(),
            "user_message": request.message,
            "target_site_url": target_site_url
        }
        
        # Re-analyze with current URL context if we navigated
        if initial_analysis.get("wants_site_change"):
            booking_analysis = await agent.analyze_booking_request(
                request.message, 
                combined_context,
                session_context.get("current_url")
            )
        else:
            booking_analysis = initial_analysis
        
        # Update context with analysis results
        combined_context.update({
            "booking_analysis": booking_analysis,
            "intent": booking_analysis.get("intent"),
            "confidence": booking_analysis.get("confidence")
        })
        
        # Handle different intents
        if booking_analysis.get("intent") == "navigate" and booking_analysis.get("wants_site_change"):
            # User just wanted to navigate to a new site
            response_message = f"Great! I've loaded {target_site_url}. How can I help you with your booking on this site?"
            
            # Update session context
            await sm.update_session_context(request.session_id, {
                "last_message": request.message,
                "site_changed": True,
                "new_site_url": target_site_url,
                "booking_analysis": booking_analysis
            })
            
            # Create DOM action for navigation
            dom_action = DOMAction(
                type="navigate",
                description=f"Navigated to {target_site_url}",
            )
            
            # Update context for response
            updated_context = Context(
                step="site_loaded",
                user_data=request.context.user_data,
                booking_progress={"site_url": target_site_url}
            )
            
            return GHLWebhookResponse(
                message=response_message,
                context=updated_context,
                dom_action=dom_action,
                status="success"
            )
        
        else:
            # Always use browser-use agent for decision making and content analysis
            response_message, action_result = await agent.decide_next_action(
                browser,
                request.message,
                combined_context
            )
            
            # Debug logging
            logger.info(f"LLM agent response: {response_message}")
            logger.info(f"Action result: {action_result}")
            
            # Update session context
            await sm.update_session_context(request.session_id, {
                "last_message": request.message,
                "last_action": action_result,
                "booking_analysis": booking_analysis,
                "current_site_url": target_site_url
            })
            
            # Create DOM action if needed
            dom_action = None
            if action_result.get("type") == "browser_action" and action_result.get("success"):
                dom_action = DOMAction(
                    type="automated",
                    description=action_result.get("description", "Browser action completed"),
                )
            elif action_result.get("type") == "ask_question":
                dom_action = DOMAction(
                    type="analyze",
                    description="Analyzed page content and asked relevant questions",
                )
            
            # Update context for response
            step = "site_analysis" if action_result.get("type") == "ask_question" else _determine_next_step(booking_analysis, action_result)
            updated_context = Context(
                step=step,
                user_data=_update_user_data(request.context.user_data, booking_analysis),
                booking_progress=combined_context.get("booking_progress", {})
            )
            
            # Use the response from decide_next_action (no need to regenerate)
            logger.info(f"Webhook response for {request.session_id}: {response_message}")
            
            return GHLWebhookResponse(
                message=response_message,
                context=updated_context,
                dom_action=dom_action,
                status="success"
            )
        
    except Exception as e:
        logger.error(f"Error processing webhook: {str(e)}")
        
        # Return error response
        return GHLWebhookResponse(
            message="I'm sorry, I'm having trouble right now. Could you please try again?",
            context=request.context,
            status="error"
        )

@router.post("/test-webhook", response_model=GHLWebhookResponse)
async def test_webhook(
    request: GHLWebhookRequest,
    sm: SessionManager = Depends(get_session_manager),
    agent: BookingLLMAgent = Depends(get_llm_agent)
):
    """
    Test endpoint for debugging webhook functionality
    """
    try:
        # Same logic as main webhook but with additional logging
        logger.info(f"TEST: Processing webhook for session {request.session_id}")
        logger.info(f"TEST: Message: {request.message}")
        logger.info(f"TEST: Site URL: {request.site_url}")
        logger.info(f"TEST: Context: {request.context}")
        
        # Call main webhook handler
        response = await handle_ghl_webhook(request, sm, agent)
        
        logger.info(f"TEST: Response: {response}")
        return response
        
    except Exception as e:
        logger.error(f"TEST: Error: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

@router.get("/sessions")
async def list_active_sessions(sm: SessionManager = Depends(get_session_manager)):
    """List all active browser sessions"""
    try:
        sessions = []
        for session_id in sm.get_active_sessions():
            context = await sm.get_session_context(session_id)
            sessions.append(context)
        
        return {"active_sessions": sessions, "count": len(sessions)}
        
    except Exception as e:
        logger.error(f"Error listing sessions: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

@router.delete("/sessions/{session_id}")
async def cleanup_session(session_id: str, sm: SessionManager = Depends(get_session_manager)):
    """Clean up a specific session"""
    try:
        await sm.cleanup_session(session_id)
        return {"message": f"Session {session_id} cleaned up successfully"}
        
    except Exception as e:
        logger.error(f"Error cleaning up session {session_id}: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

@router.post("/sessions/{session_id}/navigate")
async def navigate_session(
    session_id: str,
    site_url: str,
    sm: SessionManager = Depends(get_session_manager)
):
    """Navigate a session to a specific URL"""
    try:
        success = await sm.navigate_to_site(session_id, site_url)
        if success:
            return {"message": f"Successfully navigated to {site_url}"}
        else:
            return {"error": f"Failed to navigate to {site_url}"}
    except Exception as e:
        logger.error(f"Error navigating session {session_id} to {site_url}: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

@router.post("/validate-url")
async def validate_booking_url(request: dict):
    """Validate if a URL is a recognized booking site and suggest alternatives"""
    try:
        url = request.get("url", "").strip()
        
        # Common booking site patterns
        booking_sites = {
            "calendly.com": "Calendly - Popular scheduling platform",
            "acuityscheduling.com": "Acuity Scheduling - Professional appointment booking",
            "booksy.com": "Booksy - Beauty and wellness bookings",
            "squareup.com": "Square Appointments - Business appointment scheduling",
            "schedulicity.com": "Schedulicity - Online appointment scheduling",
            "setmore.com": "Setmore - Free appointment scheduling",
            "appointmentplus.com": "AppointmentPlus - Enterprise scheduling solution",
            "vagaro.com": "Vagaro - Salon and spa software",
            "timely.com": "Timely - Appointment booking software",
            "simplybook.me": "SimplyBook.me - Online booking system"
        }
        
        if not url:
            return {"valid": False, "suggestions": list(booking_sites.keys())}
        
        # Check if URL contains known booking sites
        for site, description in booking_sites.items():
            if site in url.lower():
                return {
                    "valid": True,
                    "recognized_site": site,
                    "description": description,
                    "url": url
                }
        
        # Check if it's a valid URL format
        import re
        url_pattern = r'^https?://[^\s/$.?#].[^\s]*$'
        if re.match(url_pattern, url):
            return {
                "valid": True,
                "recognized_site": None,
                "description": "Valid URL format but not a recognized booking platform",
                "url": url,
                "warning": "This may not be a booking site. The assistant will try to help anyway."
            }
        
        return {
            "valid": False,
            "error": "Invalid URL format",
            "suggestions": ["https://calendly.com/example", "https://acuityscheduling.com/example"]
        }
        
    except Exception as e:
        logger.error(f"Error validating URL: {str(e)}")
        return {"valid": False, "error": str(e)}

# Helper functions
async def _is_on_target_site(browser, target_url: str) -> bool:
    """Check if browser is currently on the target site"""
    try:
        page = await browser.get_current_page()
        if not page:
            return False
        
        current_url = page.url
        # Ensure target URL has protocol
        if not target_url.startswith(('http://', 'https://')):
            target_url = f"https://{target_url}"
            
        # Simple domain check - can be made more sophisticated
        target_domain = target_url.split("//")[-1].split("/")[0]
        current_domain = current_url.split("//")[-1].split("/")[0]
        
        return target_domain in current_domain
        
    except Exception:
        return False

def _determine_next_step(booking_analysis: Dict[str, Any], action_result: Dict[str, Any]) -> str:
    """Determine the next step in the booking flow"""
    if action_result.get("type") == "error":
        return "error_recovery"
    
    intent = booking_analysis.get("intent", "inquiry")
    confidence = booking_analysis.get("confidence", 0.0)
    
    if intent == "book" and confidence > 0.7:
        if booking_analysis.get("service") and booking_analysis.get("date") and booking_analysis.get("time"):
            return "confirmation"
        elif booking_analysis.get("service"):
            return "date_time_selection"
        else:
            return "service_selection"
    else:
        return "information_gathering"

def _update_user_data(current_data: UserData, booking_analysis: Dict[str, Any]) -> UserData:
    """Update user data based on booking analysis"""
    updated_data = current_data.model_dump()
    
    # Update with extracted information
    if booking_analysis.get("service"):
        updated_data["service"] = booking_analysis["service"]
    if booking_analysis.get("date"):
        updated_data["date"] = booking_analysis["date"]
    if booking_analysis.get("time"):
        updated_data["time"] = booking_analysis["time"]
    
    return UserData(**updated_data) 