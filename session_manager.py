"""
Session Manager for Browser Instances
Manages browser-use sessions for different booking sites and call sessions
"""

import os
import asyncio
import logging
from typing import Dict, Optional
from datetime import datetime, timedelta
from browser_use import BrowserSession

logger = logging.getLogger(__name__)

class SessionManager:
    """Manages browser sessions for the booking automation system"""
    
    def __init__(self):
        self.sessions: Dict[str, dict] = {}
        self.cleanup_task = None
        self.session_timeout = int(os.getenv("SESSION_TIMEOUT_MINUTES", 60))
        self.max_sessions = int(os.getenv("MAX_CONCURRENT_SESSIONS", 10))
        self._cleanup_started = False
    
    async def _ensure_cleanup_running(self):
        """Ensure the cleanup task is running (start it if not already started)"""
        if not self._cleanup_started:
            try:
                self.cleanup_task = asyncio.create_task(self._periodic_cleanup())
                self._cleanup_started = True
                logger.info("Cleanup task started")
            except Exception as e:
                logger.error(f"Failed to start cleanup task: {e}")
        
    async def get_or_create_session(self, session_id: str, site_url: str = None) -> BrowserSession:
        """Get existing session or create a new one"""
        try:
            # Ensure cleanup task is running
            await self._ensure_cleanup_running()
            
            # Check if session exists and is still valid
            if session_id in self.sessions:
                session_data = self.sessions[session_id]
                browser_session = session_data["browser_session"]
                try:
                    # Test if browser is still alive by checking if we can get current page
                    await browser_session.get_current_page()
                    # Update last activity
                    session_data["last_activity"] = datetime.now()
                    logger.info(f"Reusing existing session: {session_id}")
                    return browser_session
                except Exception:
                    # Browser is dead, remove it
                    logger.info(f"Browser for session {session_id} is dead, creating new one")
                    await self._cleanup_session(session_id)
            
            # Check session limit
            if len(self.sessions) >= self.max_sessions:
                # Clean up oldest session
                await self._cleanup_oldest_session()
            
            # Create new browser session with proper configuration
            logger.info(f"Creating new browser session: {session_id}")
            
            # Browser session configuration
            browser_session = BrowserSession(
                headless=os.getenv("BROWSER_HEADLESS", "false").lower() == "true",
                disable_security=True,  # For development - be careful in production
                user_data_dir=f"~/.config/browseruse/profiles/session_{session_id}",
                viewport={'width': 1280, 'height': 720},
                wait_for_network_idle_page_load_time=2.0,
                keep_alive=True,  # Keep browser alive between tasks
                auto_close=False  # Don't auto-close the browser
            )
            
            # Store session data
            self.sessions[session_id] = {
                "browser_session": browser_session,
                "site_url": site_url,
                "created_at": datetime.now(),
                "last_activity": datetime.now(),
                "page_history": [],
                "context": {}
            }
            
            logger.info(f"Created new session: {session_id} for site: {site_url}")
            return browser_session
            
        except Exception as e:
            logger.error(f"Error creating session {session_id}: {str(e)}")
            raise
    
    async def navigate_to_site(self, session_id: str, site_url: str) -> bool:
        """Navigate browser session to the specified booking site"""
        try:
            if session_id not in self.sessions:
                raise ValueError(f"Session {session_id} not found")
            
            browser_session = self.sessions[session_id]["browser_session"]
            
            # Ensure the URL has a protocol
            if not site_url.startswith(('http://', 'https://')):
                site_url = f"https://{site_url}"
            
            # Get or create a page
            page = await browser_session.get_current_page()
            if not page:
                page = await browser_session.new_page()
            
            # Navigate to the site
            logger.info(f"Navigating session {session_id} to {site_url}")
            await page.goto(site_url, wait_until="networkidle")
            
            # Update session data
            self.sessions[session_id]["site_url"] = site_url
            self.sessions[session_id]["last_activity"] = datetime.now()
            self.sessions[session_id]["page_history"].append({
                "url": site_url,
                "timestamp": datetime.now(),
                "action": "navigate"
            })
            
            logger.info(f"Successfully navigated to {site_url}")
            return True
            
        except Exception as e:
            logger.error(f"Error navigating to site {site_url}: {str(e)}")
            return False
    
    async def get_session_context(self, session_id: str) -> dict:
        """Get session context and current state"""
        if session_id not in self.sessions:
            return {}
        
        session_data = self.sessions[session_id]
        browser_session = session_data["browser_session"]
        
        try:
            # Get current page information
            page = await browser_session.get_current_page()
            current_url = page.url if page else None
            page_title = await page.title() if page else None
            
            return {
                "session_id": session_id,
                "site_url": session_data.get("site_url"),
                "current_url": current_url,
                "page_title": page_title,
                "created_at": session_data["created_at"].isoformat(),
                "last_activity": session_data["last_activity"].isoformat(),
                "page_history": session_data["page_history"][-5:],  # Last 5 pages
                "context": session_data.get("context", {})
            }
        except Exception as e:
            logger.error(f"Error getting session context: {str(e)}")
            return {"session_id": session_id, "error": str(e)}
    
    async def update_session_context(self, session_id: str, context_update: dict):
        """Update session context with new information"""
        if session_id in self.sessions:
            self.sessions[session_id]["context"].update(context_update)
            self.sessions[session_id]["last_activity"] = datetime.now()
    
    async def cleanup_session(self, session_id: str):
        """Clean up a specific session"""
        await self._cleanup_session(session_id)
    
    async def cleanup_all_sessions(self):
        """Clean up all sessions"""
        logger.info("Cleaning up all sessions...")
        session_ids = list(self.sessions.keys())
        for session_id in session_ids:
            await self._cleanup_session(session_id)
        
        if self.cleanup_task and not self.cleanup_task.cancelled():
            self.cleanup_task.cancel()
            try:
                await self.cleanup_task
            except asyncio.CancelledError:
                pass
        self._cleanup_started = False
    
    async def _cleanup_session(self, session_id: str):
        """Internal method to clean up a session"""
        if session_id in self.sessions:
            try:
                browser_session = self.sessions[session_id]["browser_session"]
                if browser_session:
                    await browser_session.close()
                del self.sessions[session_id]
                logger.info(f"Cleaned up session: {session_id}")
            except Exception as e:
                logger.error(f"Error cleaning up session {session_id}: {str(e)}")
    
    async def _cleanup_oldest_session(self):
        """Clean up the oldest session to make room for new ones"""
        if not self.sessions:
            return
        
        # Find the oldest session based on last activity
        oldest_session_id = min(
            self.sessions.keys(),
            key=lambda sid: self.sessions[sid]["last_activity"]
        )
        
        logger.info(f"Cleaning up oldest session: {oldest_session_id}")
        await self._cleanup_session(oldest_session_id)
    
    async def _periodic_cleanup(self):
        """Periodically clean up expired sessions"""
        try:
            while True:
                await asyncio.sleep(300)  # Check every 5 minutes instead of 1 minute
                current_time = datetime.now()
                timeout_threshold = timedelta(minutes=self.session_timeout)
                
                # Find expired sessions
                expired_sessions = []
                for session_id, session_data in self.sessions.items():
                    if current_time - session_data["last_activity"] > timeout_threshold:
                        expired_sessions.append(session_id)
                
                # Clean up expired sessions
                for session_id in expired_sessions:
                    logger.info(f"Cleaning up expired session: {session_id}")
                    await self._cleanup_session(session_id)
                    
        except asyncio.CancelledError:
            logger.info("Cleanup task cancelled")
            raise
        except Exception as e:
            logger.error(f"Error in periodic cleanup: {str(e)}")
    
    def get_active_sessions(self) -> list:
        """Get list of active session IDs"""
        return list(self.sessions.keys()) 