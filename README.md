# 🤖 LLM-Powered Booking Automation

AI-driven browser automation system that enables voice-based booking on any website through DOM automation. Integrates with GoHighLevel (GHL) voice agents using `browser-use` for intelligent web interactions.

## ✨ Features

- **Voice Agent Integration**: Seamless webhook integration with GHL voice agents
- **Universal Booking**: Works with any booking website through DOM automation (no APIs required)
- **Intelligent Decision Making**: Uses OpenAI GPT-4 or Claude for context-aware booking decisions
- **Session Management**: Maintains browser sessions throughout voice conversations
- **Real-time Automation**: Live DOM interaction using the `browser-use` library
- **Test Frontend**: Simple HTML interface for testing without voice integration
- **Dynamic URL Navigation**: Mention booking websites directly in chat messages

## 🏗️ Architecture

```
Customer Voice Call ↔ GHL Voice Agent ↔ Webhook ↔ LLM + browser-use ↔ Booking Website
```

### Core Components

1. **FastAPI Webhook Server** - Receives requests from GHL voice agents
2. **Session Manager** - Manages `browser-use` sessions per call
3. **LLM Agent** - Makes intelligent booking decisions using `browser-use`
4. **Browser Automation** - Interacts with booking sites via `browser-use`
5. **Response Generator** - Creates natural voice responses

## 🚀 Quick Start

### Prerequisites

- Python 3.11+
- OpenAI API key or Anthropic API key
- Basic understanding of webhook integration

### Installation

1. **Clone the repository**
   ```bash
   git clone <repository-url>
   cd browser-use-agent-for-bookings
   ```

2. **Set up virtual environment**
   ```bash
   python -m venv venv
   source venv/bin/activate  # On Windows: venv\Scripts\activate
   ```

3. **Install dependencies**
   ```bash
   pip install -r requirements.txt
   ```

4. **Set up environment variables**
   ```bash
   cp config.env.template .env
   # Edit .env with your API keys
   ```

5. **Run the application**
   ```bash
   python main.py
   ```

### Environment Setup

Copy `config.env.template` to `.env` and configure:

```env
# Required: At least one LLM API key
OPENAI_API_KEY=your_openai_api_key_here
ANTHROPIC_API_KEY=your_anthropic_api_key_here

# Optional: Server configuration
FASTAPI_HOST=localhost
FASTAPI_PORT=8000
DEBUG_MODE=true

# Optional: Browser settings
BROWSER_HEADLESS=false
BROWSER_TIMEOUT=30000

# Optional: Session management
SESSION_TIMEOUT_MINUTES=30
MAX_CONCURRENT_SESSIONS=10
```

## 🧪 Testing

### Web Interface

1. Start the server: `python main.py`
2. Open your browser to: `http://localhost:8000`
3. Enter a booking site URL (e.g., `https://calendly.com/example`)
4. Start chatting with the AI: *"I want to book a haircut for tomorrow at 2 PM"*

### API Testing

Send POST requests to `/api/v1/test-webhook`:

```json
{
  "session_id": "test-session-123",
  "message": "I need to book a doctor appointment for next week",
  "site_url": "https://example-booking-site.com",
  "context": {
    "step": "initial",
    "user_data": {},
    "booking_progress": {}
  }
}
```

## 📡 GHL Integration

### Webhook Endpoint

**URL**: `https://your-domain.com/api/v1/webhook`
**Method**: `POST`

### Request Format

```json
{
  "session_id": "unique-call-id",
  "message": "Customer's spoken message transcribed",
  "site_url": "https://booking-website.com",
  "context": {
    "step": "service_selection",
    "user_data": {
      "name": "John Doe",
      "date": "Friday",
      "time": "2 PM",
      "service": "haircut"
    }
  }
}
```

### Response Format

```json
{
  "message": "I found a haircut slot available on Friday at 2 PM. Should I book it?",
  "context": {
    "step": "confirmation",
    "user_data": {
      "service": "haircut",
      "date": "Friday", 
      "time": "2 PM"
    }
  },
  "dom_action": {
    "type": "automated",
    "description": "Selected time slot and service"
  },
  "status": "success"
}
```

## 🔧 Configuration

### Browser Settings

```python
# In session_manager.py
browser_config = BrowserConfig(
    headless=False,  # Set to True for production
    disable_security=True,  # For development only
    keep_alive=True
)
```

### LLM Models

The system supports multiple LLM providers:
- **OpenAI**: GPT-4o, GPT-4o-mini
- **Anthropic**: Claude-3-sonnet, Claude-3-haiku
- **And more** via langchain integrations

## 📊 Monitoring

### Health Check
```bash
GET /health
```

### Active Sessions
```bash
GET /api/v1/sessions
```

### Session Management
```bash
DELETE /api/v1/sessions/{session_id}
POST /api/v1/sessions/{session_id}/navigate
```

## 🎯 Supported Booking Sites

The system works with any booking website through DOM automation:

- ✅ **Calendly** - Appointment scheduling
- ✅ **Acuity Scheduling** - Service bookings  
- ✅ **Square Appointments** - Business scheduling
- ✅ **Fresha** - Beauty and wellness bookings
- ✅ **Custom booking sites** - Any site with forms

## 🔐 Security Considerations

- **API Keys**: Store securely in environment variables
- **Browser Security**: `disable_security=True` is for development only
- **Session Isolation**: Each session gets its own browser instance
- **Webhook Validation**: Implement signature verification for production
- **Rate Limiting**: Add rate limiting for production deployments

## 🐛 Troubleshooting

### Common Issues

1. **Browser fails to start**
   ```bash
   # Install playwright browsers
   source venv/bin/activate
   playwright install
   ```

2. **LLM API errors**
   - Check API keys in `.env` file
   - Verify API key permissions and quotas
   - Check network connectivity

3. **Session timeout issues**
   - Adjust `SESSION_TIMEOUT_MINUTES` in environment
   - Monitor session cleanup logs

4. **DOM interaction failures**
   - Enable `BROWSER_HEADLESS=false` to see browser actions
   - Check site structure changes
   - Verify site accessibility

### Debug Logging

Enable debug logging:
```env
LOG_LEVEL=DEBUG
```

View logs in real-time:
```bash
tail -f logs/app.log
```

## 🚀 Deployment

### Docker Deployment

```dockerfile
FROM python:3.11
WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt
RUN playwright install
COPY . .
EXPOSE 8000
CMD ["python", "main.py"]
```

### Production Checklist

- [ ] Set `BROWSER_HEADLESS=true`
- [ ] Configure proper CORS origins
- [ ] Set up SSL/TLS certificates
- [ ] Implement webhook signature verification
- [ ] Add rate limiting
- [ ] Set up monitoring and alerting
- [ ] Configure log rotation

## 🚀 Dynamic URL Usage

### Chat-Based URL Navigation

You can mention booking websites directly in your messages without pre-entering a URL:

**Example Messages:**
```
"I want to book a haircut on https://salon.booksy.com"
"Schedule me on calendly.com/doctor-smith"  
"Book appointment at www.acuityscheduling.com/spa"
"I need to book on setmore.com/business-name"
```

**Supported Booking Platforms:**
- Calendly (`calendly.com`)
- Acuity Scheduling (`acuityscheduling.com`)
- Booksy (`booksy.com`)
- Square Appointments (`squareup.com`)
- Schedulicity (`schedulicity.com`)
- Setmore (`setmore.com`)
- AppointmentPlus (`appointmentplus.com`)
- Vagaro (`vagaro.com`)
- Timely (`timely.com`)
- SimplyBook.me (`simplybook.me`)

### URL Detection Features

- **Automatic Recognition**: Detects URLs in natural language
- **Protocol Handling**: Automatically adds `https://` if missing
- **Multiple URL Support**: Handles multiple URLs in one message
- **Fallback Support**: Still supports pre-entered URL field
- **Smart Navigation**: Only navigates when user intends to change sites

## 📋 API Endpoints

### Main Endpoints

- `POST /api/v1/webhook` - Main GHL webhook endpoint
- `POST /api/v1/test-webhook` - Test endpoint for debugging
- `POST /api/v1/validate-url` - Validate booking site URLs
- `GET /api/v1/sessions` - List active browser sessions
- `DELETE /api/v1/sessions/{session_id}` - Cleanup specific session
- `POST /api/v1/sessions/{session_id}/navigate` - Navigate session to URL

## 🧠 How It Works

### URL Detection & Navigation Flow

1. **Message Analysis**: LLM extracts URLs and booking intent from user message
2. **Dynamic Navigation**: If new URL detected, browser navigates automatically  
3. **Context Awareness**: System remembers current site and user preferences
4. **Intelligent Actions**: LLM decides next steps based on DOM and user intent
5. **Natural Responses**: Generates conversational responses for voice integration

### Architecture Components

- **`llm_agent.py`**: LLM decision making and URL extraction
- **`webhook_handler.py`**: FastAPI endpoints and request routing  
- **`session_manager.py`**: Browser session lifecycle management
- **`static/index.html`**: Test frontend with URL detection

## 🎯 Usage Examples

### Basic Booking Flow

```
User: "I want to book a haircut on booksy.com/salon123"
Assistant: "Great! I've loaded the salon's booking page. What day would you prefer?"

User: "Tomorrow at 2 PM"  
Assistant: "I'm looking for available slots tomorrow afternoon..."
```

### Site Switching

```
User: "Actually, let me try calendly.com/stylist-jane instead"
Assistant: "I've switched to Jane's Calendly page. What service do you need?"
```

## 🤝 Contributing

1. Fork the repository
2. Create a feature branch: `git checkout -b feature/amazing-feature`
3. Commit changes: `git commit -m 'Add amazing feature'`
4. Push to branch: `git push origin feature/amazing-feature`
5. Open a Pull Request

## 📜 License

This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.

## 🙏 Acknowledgments

- [browser-use](https://github.com/browser-use/browser-use) - Excellent browser automation library
- [FastAPI](https://fastapi.tiangolo.com/) - Modern web framework
- [LangChain](https://langchain.com/) - LLM integration framework
- [GoHighLevel](https://gohighlevel.com/) - Voice agent platform

---

**Note**: This is an MVP implementation. For production use, additional security, error handling, and optimization features should be implemented. 