// TypeScript type definitions

export interface Message {
  id: number;
  text: string;
  sender: 'user' | 'bot';
  references?: Reference[];
}

export interface Reference {
  label: string;
  page: number;
}

export interface ChatHistoryMessage {
  role: 'user' | 'assistant';
  content: string;
}

export interface ApiOutputs {
  history: ChatHistoryMessage[];
  pdf_url?: string;
  selected_year?: number;
  page_number?: number;
  auto_scroll_page?: number;
  references?: Reference[];
}

export interface ApiResponse {
  outputs: ApiOutputs;
}

export interface PdfOptions {
  cMapUrl: string;
  cMapPacked: boolean;
}

