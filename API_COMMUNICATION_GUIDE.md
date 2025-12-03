# API Communication Guide - Frontend to Backend

This document explains how the frontend sends requests and receives responses for chat, PDFs, and references.

## Configuration

### API Base URL
The frontend uses an environment variable to configure the backend URL:

```javascript
// src/App.js line 11
const API_BASE_URL = process.env.REACT_APP_API_URL || 'http://localhost:8000';
```

**For hosting:** Set `REACT_APP_API_URL` environment variable to your backend URL:
- Development: `http://localhost:8000`
- Production: `https://your-backend-domain.com` (or your backend URL)

---

## 1. Chat Request & Response Flow

### Sending Chat Message

**Location:** `src/App.js` - `handleSendMessage()` function (lines 327-478)

**Request:**
```javascript
// POST request to /ask endpoint
const response = await fetch(`${API_BASE_URL}/ask`, {
  method: 'POST',
  headers: {
    'Content-Type': 'application/json',
  },
  body: JSON.stringify({
    message: userMessage,        // User's question
    history: chatHistory,         // Previous conversation history
    current_pdf_html: null        // Not used in current implementation
  })
});
```

**Request Body Structure:**
```json
{
  "message": "What is the code for diabetes?",
  "history": [
    {"role": "user", "content": "Previous question"},
    {"role": "assistant", "content": "Previous answer"}
  ],
  "current_pdf_html": null
}
```

### Receiving Chat Response

**Response Structure:**
```json
{
  "outputs": {
    "history": [
      {"role": "user", "content": "What is the code for diabetes?"},
      {"role": "assistant", "content": "The code for diabetes is E11.9...\n\n---\n*References in PDF:*\n- Ref 1 – page 45 (FY 2024)"}
    ],
    "cleared_input": "",
    "pdf_html": "<iframe>...</iframe>",
    "ref_selector_update": {...},
    "selected_year": 2024,
    "selected_pdf_path": "/path/to/ICD-10-CM FY2024.pdf"
  }
}
```

**Frontend Processing:**
```javascript
// Extract response data
const data = await response.json();
const outputs = data.outputs;

// Update chat history
const updatedHistory = outputs.history || [];
setChatHistory(updatedHistory);

// Extract the last assistant message
const lastAssistantMsg = updatedHistory
  .filter(msg => msg.role === 'assistant')
  .slice(-1)[0];

// Display bot message
const botMessage = {
  id: messages.length + 2,
  text: lastAssistantMsg.content,  // Contains answer + references
  sender: 'bot'
};
setMessages(prev => [...prev, botMessage]);
```

---

## 2. PDF Loading Flow

### PDF URL Construction

**Location:** `src/App.js` line 391

After receiving the chat response, the frontend constructs the PDF URL:

```javascript
if (outputs.selected_year) {
  const newYear = outputs.selected_year;  // e.g., 2024
  const pdfUrl = `${API_BASE_URL}/pdf/${newYear}`;  // e.g., "http://localhost:8000/pdf/2024"
  
  setSelectedYear(newYear);
  setPdfFile(pdfUrl);  // This triggers PDF loading
  setPageNumber(1);
}
```

### PDF Request

**Request Type:** GET request (automatic by react-pdf library)

**URL Format:** `${API_BASE_URL}/pdf/{year}`

**Example:**
- `GET http://localhost:8000/pdf/2024`
- `GET http://localhost:8000/pdf/2025`

**Backend Response:**
- Content-Type: `application/pdf`
- Returns the actual PDF file binary data
- Headers include CORS permissions

**Frontend Usage:**
```javascript
// react-pdf automatically fetches the PDF when pdfFile state is set
<Document
  file={pdfFile}  // URL: "http://localhost:8000/pdf/2024"
  onLoadSuccess={onDocumentLoadSuccess}
  ...
>
```

---

## 3. Reference Numbers Extraction & Usage

### Reference Parsing

**Location:** `src/App.js` - `parseReferences()` function (lines 224-261)

The frontend extracts reference numbers from the bot's response text using regex:

**Response Text Format:**
```
The code for diabetes is E11.9...

---
*References in PDF:*
- Ref 1 – page 45 (FY 2024)
- Ref 2 – page 123 (FY 2024)
```

**Parsing Logic:**
```javascript
function parseReferences(text) {
  const matches = [];
  
  // Regex pattern matches: "- Ref 1 – page 5 (FY 2024)"
  const refPattern = /- (Ref \d+)(?:\s*[–—]\s*page\s*(\d+))?(?:\s*\(FY \d+\))?/g;
  
  let match;
  while ((match = refPattern.exec(text)) !== null) {
    const refNumber = match[1];      // "Ref 1"
    const pageNumStr = match[2];     // "45"
    
    if (pageNumStr) {
      const pageNum = parseInt(pageNumStr, 10);
      matches.push({
        label: `${refNumber} – page ${pageNumStr}`,
        page: pageNum
      });
    }
  }
  
  return matches;  // [{label: "Ref 1 – page 45", page: 45}, ...]
}
```

### Reference Display

**Location:** `src/App.js` lines 517-535

References are displayed as clickable buttons below bot messages:

```javascript
{message.sender === 'bot' && messageRefs.length > 0 ? (
  <div className="reference-buttons">
    <div className="reference-buttons-label">References:</div>
    {messageRefs.map((ref, idx) => (
      <button
        key={`ref-${message.id}-${idx}`}
        className="reference-button"
        onClick={() => handleReferenceClick(ref.page)}
        title={`Go to page ${ref.page}`}
      >
        Ref {idx + 1}
      </button>
    ))}
  </div>
) : null}
```

### Reference Click Handler

**Location:** `src/App.js` - `handleReferenceClick()` function (lines 292-325)

When a reference button is clicked:

```javascript
function handleReferenceClick(pageNum) {
  const targetPage = pageNum && pageNum >= 1 ? pageNum : 1;
  setPageNumber(targetPage);
  
  // Scroll to the specific page in the PDF viewer
  const pageElement = pageRefs.current[targetPage];
  const container = pdfDisplayRef.current;
  
  if (pageElement && container) {
    const pageTop = pageElement.offsetTop;
    container.scrollTo({
      top: pageTop - 20,
      behavior: 'smooth'
    });
  }
}
```

---

## Complete Request/Response Flow Diagram

```
User Types Message
    ↓
Frontend: handleSendMessage()
    ↓
POST /ask
{
  "message": "What is diabetes code?",
  "history": [...],
  "current_pdf_html": null
}
    ↓
Backend: Processes with Gemini AI
    ↓
Response:
{
  "outputs": {
    "history": [...],
    "selected_year": 2024,
    ...
  }
}
    ↓
Frontend: Extracts response
    ↓
1. Parse references from text → [{page: 45}, {page: 123}]
2. Construct PDF URL → GET /pdf/2024
3. Display bot message with reference buttons
4. Load PDF and auto-scroll to first reference page
```

---

## Environment Variables for Hosting

### Frontend (.env file)

Create a `.env` file in the root directory:

```env
REACT_APP_API_URL=https://your-backend-api.com
```

Or for development:
```env
REACT_APP_API_URL=http://localhost:8000
```

### Building for Production

```bash
# Set environment variable and build
REACT_APP_API_URL=https://your-backend-api.com npm run build

# Or create .env.production file
REACT_APP_API_URL=https://your-backend-api.com
```

---

## Backend Endpoints Summary

| Endpoint | Method | Purpose | Request Body | Response |
|----------|--------|---------|--------------|----------|
| `/ask` | POST | Send chat message | `{message, history, current_pdf_html}` | `{outputs: {history, selected_year, ...}}` |
| `/pdf/{year}` | GET | Get PDF file | None (URL param: year) | PDF binary file |
| `/health` | GET | Health check | None | `{status, available_years, ...}` |
| `/` | GET | API info | None | `{status, endpoints, ...}` |

---

## Important Notes for Hosting

1. **CORS Configuration:** The backend already has CORS enabled for all origins. If you need to restrict it, modify `backend/app.py` lines 508-513.

2. **API URL:** Make sure `REACT_APP_API_URL` points to your deployed backend URL, not `localhost`.

3. **HTTPS:** If your frontend is on HTTPS, your backend should also be on HTTPS (or configure CORS properly).

4. **PDF Loading:** The PDF is loaded directly via URL, so the backend must be accessible from the frontend's domain.

5. **Error Handling:** The frontend includes error handling (lines 466-476) that shows a message if the backend is unreachable.

