import os
import re
import time
from pathlib import Path
from typing import Dict, Optional, List, Tuple, Any

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel
from fastapi.middleware.cors import CORSMiddleware

from google import genai
from google.genai import types

# Load environment variables
load_dotenv()
API_KEY = os.getenv("GEMINI_API_KEY")
if not API_KEY:
    raise ValueError("GEMINI_API_KEY not found in .env")

client = genai.Client(api_key=API_KEY)

# Base folder for PDFs
BASE_FOLDER = Path(__file__).parent / "guidelines"
if not BASE_FOLDER.exists():
    raise FileNotFoundError(f"Base folder not found: {BASE_FOLDER.resolve()}")


def gr_update_shim(**kwargs) -> Dict[str, Any]:
    """Return a JSON-friendly representation of gr.update(...)"""
    out = {"__gr_update__": True}
    out.update(kwargs)
    return out


def discover_year_to_pdf(base_folder: Path) -> Dict[int, Path]:
    """Discover all PDFs and map them to their year."""
    year_to_pdf: Dict[int, Path] = {}

    for pdf_path in base_folder.rglob("*.pdf"):
        m = re.search(r"(20\d{2})(?=\.pdf$)", pdf_path.name)
        if m:
            year = int(m.group(1))
            year_to_pdf[year] = pdf_path

    if not year_to_pdf:
        raise RuntimeError(
            f"No year-stamped PDFs found under {base_folder}. "
            "Ensure filenames end with a 4-digit year, e.g. ...2026.pdf."
        )

    print(f"Discovered {len(year_to_pdf)} PDF(s): {sorted(year_to_pdf.keys())}")
    return year_to_pdf


YEAR_TO_PDF = discover_year_to_pdf(BASE_FOLDER)
YEAR_TO_STORE: Dict[int, str] = {}


def create_store_and_upload(pdf_path: Path, year: int) -> str:
    """Create a File Search store, upload and index the PDF."""
    if not pdf_path.exists():
        raise FileNotFoundError(f"PDF for {year} not found at: {pdf_path.resolve()}")

    store_display_name = f"ICD-10-CM {year} Medical Encoding Store"
    file_search_store = client.file_search_stores.create(
        config={"display_name": store_display_name}
    )
    store_name = file_search_store.name

    print(f"Uploading and indexing PDF for {year}...")
    operation = client.file_search_stores.upload_to_file_search_store(
        file=str(pdf_path),
        file_search_store_name=store_name,
        config={
            "display_name": pdf_path.name,
            "chunking_config": {
                "white_space_config": {
                    "max_tokens_per_chunk": 400,
                    "max_overlap_tokens": 40,
                }
            },
        },
    )

    while not operation.done:
        time.sleep(5)
        operation = client.operations.get(operation)
    print(f"PDF for {year} indexed successfully.")

    return store_name


def get_store_for_year(year: int) -> str:
    """Return a File Search store name for the given year. Create if needed."""
    if year not in YEAR_TO_PDF:
        raise ValueError(
            f"No ICD-10 PDF found for year {year}. "
            f"Available years: {sorted(YEAR_TO_PDF.keys())}"
        )

    if year in YEAR_TO_STORE:
        return YEAR_TO_STORE[year]

    store_name = create_store_and_upload(YEAR_TO_PDF[year], year)
    YEAR_TO_STORE[year] = store_name
    return store_name


def extract_year_from_text(text: str) -> Optional[int]:
    """Extract a 4-digit year (20xx) from text. Returns None if not found."""
    candidates = re.findall(r"20\d{2}", text)
    return int(candidates[-1]) if candidates else None


def choose_year_for_question(message: str) -> int:
    """Choose which year to use based on the question."""
    year_in_text = extract_year_from_text(message)
    available_years = sorted(YEAR_TO_PDF.keys())

    if year_in_text is not None:
        if year_in_text in YEAR_TO_PDF:
            return year_in_text
        else:
            raise ValueError(
                f"You requested year {year_in_text}, but I only have PDFs for: {available_years}."
            )

    return available_years[-1]


MEDICAL_ENCODER_SYSTEM_PROMPT = """
You are a senior medical encoder specializing in ICD-10-CM coding.

You are answering questions using ONLY the content from the selected ICD-10-CM PDF manual for a specific fiscal year.

IMPORTANT INSTRUCTIONS:
- The PDF manual contains comprehensive information. Search thoroughly before concluding information is not available.
- If the user asks about a term or concept, search the PDF for that exact term, related terms, synonyms, and variations.
- The PDF may contain information under different headings, chapters, or sections than expected.
- Look for information in multiple places: index, chapters, appendices, guidelines, and notes.
- If you find ANY relevant information in the PDF (even if it's not a direct code), share it.
- Only state that information is NOT in the PDF if you have thoroughly searched and confirmed it's truly absent.

CRITICAL: PAGE NUMBER REQUIREMENT:
- ALWAYS mention the specific page number(s) where you found the information in the PDF.
- When referencing information, explicitly state "on page X" or "located on page X" or "found on page X".
- If information spans multiple pages, mention all relevant page numbers.
- Example: "This information is located on page 45 of the 2024 ICD-10-CM manual" or "The code is defined on page 123".

Behavior and style:
- Use formal, precise medical coding language.
- Reference ICD-10-CM chapters/blocks/sections when the PDF provides them.
- ALWAYS include page numbers when citing information from the PDF.
- Explain any relevant inclusion, exclusion, and "code first" / "use additional code" notes.
- If multiple codes are possible, explain how to choose the correct one.
- Quote or reference specific sections from the PDF when available, including page numbers.
- If the PDF contains related information (even if not exact match), explain what IS in the PDF and where (with page numbers).
- Do NOT invent or hallucinate codes that are not present or supported by the manual.
- Act like you are mentoring a junior encoder and justify your choices.
- Do not say or mention "As a senior medical encoder".
- Be thorough: if a term appears anywhere in the PDF, mention where it appears (with page number) and what it says.
"""


def build_pdf_iframe(pdf_path: str, page: Optional[int] = None) -> str:
    """Build an HTML iframe that displays the PDF."""
    src = pdf_path
    if page is not None:
        src = f"{pdf_path}#page={page}"
    return f'''
    <iframe
        src="{src}"
        style="width:100%;height:100vh;border:none;"
        type="application/pdf">
    </iframe>
    '''


def extract_page_from_chunk(chunk) -> Optional[int]:
    """Extract page number from a grounding chunk using multiple methods."""
    page = None
    
    # Method 1: Try segment.start_index
    seg = getattr(chunk, "segment", None)
    if seg:
        start_index = getattr(seg, "start_index", None)
        if start_index:
            if hasattr(start_index, 'page_number'):
                page = getattr(start_index, 'page_number', None)
            elif hasattr(start_index, 'page'):
                page = getattr(start_index, 'page', None)
            elif isinstance(start_index, dict):
                page = start_index.get('page_number') or start_index.get('page')
            else:
                # Try all attributes that might contain page info
                for attr in dir(start_index):
                    if not attr.startswith('_') and ('page' in attr.lower() or 'num' in attr.lower()):
                        try:
                            potential_page = getattr(start_index, attr)
                            if potential_page is not None and isinstance(potential_page, (int, str)):
                                try:
                                    page_int = int(potential_page)
                                    if 1 <= page_int <= 10000:
                                        page = page_int
                                        break
                                except (ValueError, TypeError):
                                    pass
                        except Exception:
                            pass
        
        # Method 2: Try segment.end_index
        if page is None:
            end_index = getattr(seg, "end_index", None)
            if end_index and hasattr(end_index, 'page_number'):
                page = getattr(end_index, 'page_number', None)
        
        # Method 3: Try segment attributes
        if page is None:
            for attr in ['page_number', 'page']:
                if hasattr(seg, attr):
                    page = getattr(seg, attr)
                    if page is not None:
                        break
    
    # Method 4: Try chunk attributes
    if page is None:
        page = getattr(chunk, "page", None)
    
    # Method 5: Try file_search_result
    if page is None:
        file_search_result = getattr(chunk, "file_search_result", None)
        if file_search_result:
            page = getattr(file_search_result, "page_number", None)
            if page is None:
                for attr in ['page', 'page_num', 'pageIndex']:
                    if hasattr(file_search_result, attr):
                        page = getattr(file_search_result, attr)
                        if page is not None:
                            break
    
    # Validate page number
    if page is not None:
        try:
            page = int(page)
            if page < 1 or page > 10000:
                return None
            return page
        except (ValueError, TypeError):
            return None
    
    return None


def extract_pdf_references(response, default_year: int) -> List[Dict[str, Any]]:
    """Extract references with page numbers from the model's grounding metadata."""
    refs = []
    try:
        cand = response.candidates[0]
    except Exception:
        return refs

    gm = getattr(cand, "grounding_metadata", None)
    if not gm:
        return refs

    chunks = getattr(gm, "grounding_chunks", None) or []
    
    for idx, ch in enumerate(chunks):
        page = extract_page_from_chunk(ch)
        
        if page is not None:
            label = f"Ref {idx+1} – page {page}"
            refs.append({"label": label, "page": page, "year": default_year})
        else:
            label = f"Ref {idx+1}"
            refs.append({"label": label, "page": None, "year": default_year})
    
    return refs


def extract_page_from_text(text: str) -> Optional[int]:
    """Extract page number from text using multiple patterns."""
    patterns = [
        r'(?:located\s+)?(?:on\s+)?page\s+(\d+)',
        r'page\s+(\d+)\s+of',
        r'page\s+(\d+)\s+in',
        r'\(page\s+(\d+)\)',
        r'p\.\s*(\d+)',
        r'p\s+(\d+)',
        r'page\s+(\d+)',
    ]
    
    for pattern in patterns:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            try:
                page_num = int(match.group(1))
                if 1 <= page_num <= 10000:
                    return page_num
            except (ValueError, IndexError):
                continue
    
    return None


def build_conversation_context_from_history(history: List[dict]) -> str:
    """Build conversation context from history."""
    if not history:
        return ""

    pairs = []
    current_user = None
    for msg in history:
        role = msg.get("role")
        content = msg.get("content", "")
        if role == "user":
            current_user = content
        elif role == "assistant" and current_user is not None:
            pairs.append((current_user, content))
            current_user = None

    pairs = pairs[-5:]
    if not pairs:
        return ""

    ctx = "Conversation so far:\n"
    for u, a in pairs:
        ctx += f"User: {u}\nAssistant: {a}\n"
    return ctx


def answer_question_as_medical_encoder(
    message: str,
    history: list,
    current_pdf_html: str
) -> Tuple[List[dict], str, str, Dict[str, Any], Optional[int], Optional[str]]:
    """Main RAG function used by the UI."""
    if not message or not message.strip():
        return history, "", current_pdf_html, gr_update_shim(choices=[], value=None), None, None

    if history is None:
        history = []

    try:
        target_year = choose_year_for_question(message)
    except Exception as e:
        bot_msg = f"⚠ {e}"
        history = history + [
            {"role": "user", "content": message},
            {"role": "assistant", "content": bot_msg},
        ]
        return history, "", current_pdf_html, gr_update_shim(choices=[], value=None), None, None

    try:
        store_name = get_store_for_year(target_year)
    except Exception as e:
        bot_msg = f"⚠ {e}"
        history = history + [
            {"role": "user", "content": message},
            {"role": "assistant", "content": bot_msg},
        ]
        return history, "", current_pdf_html, gr_update_shim(choices=[], value=None), None, None

    conversation_context = build_conversation_context_from_history(history)

    user_prompt = f"""
{MEDICAL_ENCODER_SYSTEM_PROMPT}

Fiscal year to use: {target_year}

{conversation_context}

User question (about ICD-10-CM coding based on the {target_year} ICD-10-CM PDF manual):
{message}

CRITICAL SEARCH INSTRUCTIONS:
1. Use the file search tool to search the {target_year} ICD-10-CM PDF thoroughly
2. Search for the EXACT terms mentioned in the question
3. Search for RELATED terms, synonyms, abbreviations, and variations
4. Search in ALL sections: chapters, guidelines, appendices, index, notes, and examples
5. If you find ANY mention of the concept (even if not a direct code), provide that information
6. Quote the exact text from the PDF when available
7. **MANDATORY: ALWAYS include the specific page number(s) where you found the information**
   - State explicitly: "This information is located on page X" or "found on page X" or "on page X"
   - If information spans multiple pages, mention all page numbers
   - Example: "The code is defined on page 45 of the 2024 manual" or "This information appears on pages 123-125"

IMPORTANT: The PDF is comprehensive. If the user mentions something, it likely exists in the PDF somewhere.
Do NOT say information is "not in the PDF" unless you have searched extensively using multiple search terms.
If you find related or similar information, share it even if it's not an exact match.

Answer based on what you ACTUALLY FIND in the PDF. Be specific and cite locations WITH PAGE NUMBERS.
"""

    try:
        response = client.models.generate_content(
            model="gemini-2.5-flash",
            contents=user_prompt,
            config=types.GenerateContentConfig(
                tools=[
                    types.Tool(
                        file_search=types.FileSearch(
                            file_search_store_names=[store_name]
                        )
                    )
                ],
                temperature=0.3,
                max_output_tokens=1500,
                response_mime_type=None,
            ),
        )

        answer_text = response.text or "(No text returned from model.)"

        # Extract references from grounding metadata
        refs = extract_pdf_references(response, target_year)

        # If no page numbers in metadata, try extracting from answer text
        if refs and all(r.get('page') is None for r in refs):
            page_mentions = re.findall(r'(?:page|p\.?)\s*(\d+)', answer_text, re.IGNORECASE)
            if page_mentions:
                for i, page_str in enumerate(page_mentions[:len(refs)]):
                    try:
                        page_num = int(page_str)
                        if 1 <= page_num <= 10000:
                            refs[i]['page'] = page_num
                            refs[i]['label'] = f"Ref {i+1} – page {page_num}"
                    except ValueError:
                        pass

        # Extract page numbers for references without pages
        refs_with_pages = [r for r in refs if r.get('page') is not None]
        refs_without_pages = [r for r in refs if r.get('page') is None]
        
        if refs_without_pages:
            # Try to match ref numbers with page numbers in text
            ref_page_pattern = re.compile(r'Ref\s+(\d+)[\s,()]*(?:page|p\.?)\s*(\d+)', re.IGNORECASE)
            matches = ref_page_pattern.findall(answer_text)
            for ref_num_str, page_str in matches:
                try:
                    ref_idx = int(ref_num_str) - 1
                    page_num = int(page_str)
                    if 0 <= ref_idx < len(refs) and 1 <= page_num <= 10000:
                        if refs[ref_idx].get('page') is None:
                            refs[ref_idx]['page'] = page_num
                            refs[ref_idx]['label'] = f"Ref {ref_idx+1} – page {page_num}"
                except (ValueError, IndexError):
                    pass

        # Only keep references with valid page numbers
        final_refs = [r for r in refs if r.get('page') is not None and isinstance(r.get('page'), int)]
        refs = final_refs

        # If still no references, try extracting any page number from text
        if not refs:
            page_num = extract_page_from_text(answer_text)
            if page_num:
                refs = [{"label": f"Ref 1 – page {page_num}", "page": page_num, "year": target_year}]

        # Add references section to answer text
        if refs:
            answer_text += "\n\n---\n*References in PDF:*\n"
            for r in refs:
                answer_text += f"- {r['label']} (FY {r['year']})\n"
        else:
            # Last resort: extract any page number and add it
            page_num = extract_page_from_text(answer_text)
            if page_num:
                answer_text += "\n\n---\n*References in PDF:*\n"
                answer_text += f"- Ref 1 – page {page_num} (FY {target_year})\n"
                refs = [{"label": f"Ref 1 – page {page_num}", "page": page_num, "year": target_year}]

        history = history + [
            {"role": "user", "content": message},
            {"role": "assistant", "content": answer_text},
        ]

        pdf_path = str(YEAR_TO_PDF[target_year])
        first_page = refs[0]["page"] if refs and refs[0].get("page") else None
        pdf_html = build_pdf_iframe(pdf_path, page=first_page)

        choices = [r["label"] for r in refs]
        ref_selector_update = gr_update_shim(
            choices=choices,
            value=choices[0] if choices else None
        )

        return history, "", pdf_html, ref_selector_update, target_year, pdf_path

    except Exception as e:
        bot_msg = f"Error while answering: {e}"
        history = history + [
            {"role": "user", "content": message},
            {"role": "assistant", "content": bot_msg},
        ]
        return history, "", current_pdf_html, gr_update_shim(choices=[], value=None), None, None


# FastAPI Application
app = FastAPI(
    title="ICD-10-CM Chatbot API",
    description="API for ICD-10-CM medical coding chatbot with PDF serving",
    version="1.0.0"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/")
def root():
    """Root endpoint to verify server is running."""
    return {
        "status": "ok",
        "message": "ICD-10-CM Chatbot API is running",
        "available_years": sorted(YEAR_TO_PDF.keys()),
        "endpoints": {
            "health": "/health",
            "pdf": "/pdf/{year}",
            "ask": "/ask",
            "docs": "/docs"
        }
    }


@app.get("/health")
def health_check():
    """Health check endpoint."""
    pdf_info = {}
    for year, pdf_path in YEAR_TO_PDF.items():
        pdf_info[year] = {
            "path": str(pdf_path),
            "exists": pdf_path.exists(),
            "resolved": str(pdf_path.resolve()) if pdf_path.exists() else None
        }
    
    return {
        "status": "ok",
        "available_years": sorted(YEAR_TO_PDF.keys()),
        "base_folder": str(BASE_FOLDER.resolve()),
        "base_folder_exists": BASE_FOLDER.exists(),
        "pdfs": pdf_info
    }


@app.get("/pdf/{year}")
async def serve_pdf(year: int):
    """Serve PDF file for a given year."""
    if year not in YEAR_TO_PDF:
        available_years = sorted(YEAR_TO_PDF.keys())
        raise HTTPException(
            status_code=404,
            detail=f"PDF for year {year} not found. Available years: {available_years}"
        )
    
    pdf_path = YEAR_TO_PDF[year]
    resolved_path = pdf_path.resolve()
    
    if not resolved_path.exists():
        raise HTTPException(
            status_code=404,
            detail=f"PDF file not found at {resolved_path}"
        )
    
    return FileResponse(
        path=str(resolved_path),
        media_type="application/pdf",
        filename=pdf_path.name,
        headers={
            "Access-Control-Allow-Origin": "*",
            "Access-Control-Allow-Methods": "GET, OPTIONS",
            "Access-Control-Allow-Headers": "*",
            "Content-Disposition": f'inline; filename="{pdf_path.name}"',
        }
    )


@app.options("/pdf/{year}")
async def serve_pdf_options(year: int):
    """Handle OPTIONS request for CORS."""
    return {"status": "ok"}


class AskRequest(BaseModel):
    message: str
    history: Optional[List[dict]] = None
    current_pdf_html: Optional[str] = None


@app.post("/ask")
def ask_endpoint(req: AskRequest):
    """Handle question requests and return responses."""
    message = req.message
    history = req.history or []
    current_pdf_html = req.current_pdf_html or ""

    outputs = answer_question_as_medical_encoder(message, history, current_pdf_html)

    return {
        "outputs": {
            "history": outputs[0],
            "cleared_input": outputs[1],
            "pdf_html": outputs[2],
            "ref_selector_update": outputs[3],
            "selected_year": outputs[4],
            "selected_pdf_path": outputs[5],
        }
    }


class RefSelectedRequest(BaseModel):
    selected_label: Optional[str] = None
    year: Optional[int] = None
    pdf_path: Optional[str] = None


@app.post("/ref_selected")
def ref_selected_endpoint(req: RefSelectedRequest):
    """Handle reference selection and return updated PDF HTML."""
    selected_label = req.selected_label
    pdf_path = req.pdf_path

    if not selected_label or not pdf_path:
        return {"pdf_html": ""}

    m = re.search(r"(\d+)$", selected_label)
    page = int(m.group(1)) if m else None

    pdf_html = build_pdf_iframe(pdf_path, page=page)
    return {"pdf_html": pdf_html}
