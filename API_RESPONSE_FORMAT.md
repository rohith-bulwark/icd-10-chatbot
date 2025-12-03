# API Response Format

The frontend now expects all data (message, PDF URL, page numbers, references) to come directly from the API. No parsing or processing is done on the frontend.

## Expected API Response Structure

The `/ask` endpoint should return data in the following format:

```json
{
  "outputs": {
    "history": [
      {
        "role": "user",
        "content": "What is the code for diabetes?"
      },
      {
        "role": "assistant",
        "content": "The code for diabetes is E11.9..."
      }
    ],
    "pdf_url": "http://localhost:8000/pdf/2024",
    "selected_year": 2024,
    "page_number": 45,
    "auto_scroll_page": 45,
    "references": [
      {
        "label": "Ref 1 – page 45",
        "page": 45
      },
      {
        "label": "Ref 2 – page 123",
        "page": 123
      }
    ]
  }
}
```

## Field Descriptions

### Required Fields

- **`history`** (array): Chat history with user and assistant messages
  - Each message has `role` ("user" or "assistant") and `content` (string)
  - The last assistant message is displayed in the chat

### Optional Fields (for PDF and References)

- **`pdf_url`** (string): Full URL to the PDF file
  - Example: `"http://localhost:8000/pdf/2024"`
  - If not provided, frontend will construct from `selected_year` as fallback

- **`selected_year`** (number): Year of the PDF (e.g., 2024)
  - Used as fallback if `pdf_url` is not provided
  - Frontend will construct: `${API_BASE_URL}/pdf/${selected_year}`

- **`page_number`** or **`auto_scroll_page`** (number): Page number to scroll to
  - If not provided, frontend will use first reference page as fallback
  - Should be >= 1

- **`references`** (array): Array of reference objects
  - Each reference has:
    - `label` (string): Display label, e.g., "Ref 1 – page 45"
    - `page` (number): Page number to navigate to when clicked
  - If not provided, no reference buttons will be shown

## Frontend Behavior

### Message Display
- Uses `lastAssistantMsg.content` directly from history
- No text processing or parsing
- Displays message text as-is from API

### PDF Loading
1. **Priority 1:** Use `outputs.pdf_url` if provided
2. **Priority 2:** Construct from `outputs.selected_year` if `pdf_url` not provided
3. If neither provided, PDF won't load

### Page Scrolling
1. **Priority 1:** Use `outputs.page_number` or `outputs.auto_scroll_page`
2. **Priority 2:** Use first reference page (`references[0].page`) if available
3. If none provided, no auto-scroll

### References
- Uses `outputs.references` array directly
- Each reference button shows the `label` and navigates to `page` when clicked
- No parsing of message text for references

## Backend Implementation Notes

The backend should:
1. Extract references from the response and format them as an array
2. Provide the complete PDF URL (not just the year)
3. Provide the page number to scroll to
4. Format the message text as desired (frontend won't modify it)

## Example Backend Response

```python
return {
    "outputs": {
        "history": updated_history,
        "pdf_url": f"{API_BASE_URL}/pdf/{target_year}",
        "selected_year": target_year,
        "page_number": first_page_number,  # or auto_scroll_page
        "references": [
            {"label": f"Ref {i+1} – page {page}", "page": page}
            for i, page in enumerate(page_numbers)
        ]
    }
}
```


The frontend is now a pure display layer that receives and shows data from the API without any processing.

