import React, { useState, useEffect, useRef, useCallback } from 'react';
import { Document, Page, pdfjs } from 'react-pdf';
import 'react-pdf/dist/Page/AnnotationLayer.css';
import 'react-pdf/dist/Page/TextLayer.css';
import type { Message, Reference, ChatHistoryMessage, ApiResponse, ApiOutputs, PdfOptions } from './types';

// Set up PDF.js worker - required for PDF rendering
pdfjs.GlobalWorkerOptions.workerSrc = `${process.env.PUBLIC_URL || ''}/pdf.worker.min.mjs`;

// Backend API URL - configured via environment variable
const API_BASE_URL: string = process.env.REACT_APP_API_URL || 'http://localhost:8000';

// PDF options - using version-agnostic URL that matches installed pdfjs-dist version
const pdfOptions: PdfOptions = {
  cMapUrl: `https://unpkg.com/pdfjs-dist@${pdfjs.version}/cmaps/`,
  cMapPacked: true,
};

const App: React.FC = () => {
  const [numPages, setNumPages] = useState<number | null>(null);
  const [pdfFile, setPdfFile] = useState<string | null>(null);
  const [messages, setMessages] = useState<Message[]>([
    { 
      id: 1, 
      text: 'Hello! I\'m your ICD-10-CM coding assistant. Ask me questions about medical coding, and I\'ll help you find the relevant information in the PDF manual.', 
      sender: 'bot' 
    }
  ]);
  const [inputMessage, setInputMessage] = useState<string>('');
  const [isLoading, setIsLoading] = useState<boolean>(false);
  const [chatHistory, setChatHistory] = useState<ChatHistoryMessage[]>([]);
  const [selectedYear, setSelectedYear] = useState<number | null>(null);
  const [autoScrollPage, setAutoScrollPage] = useState<number | null>(null);
  
  const messagesEndRef = useRef<HTMLDivElement>(null);
  const pdfDisplayRef = useRef<HTMLDivElement>(null);
  const pageRefs = useRef<{ [key: number]: HTMLDivElement }>({});

  // Scroll to bottom of chat when new messages arrive
  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages]);

  // Auto-scroll to page when PDF loads and autoScrollPage is set (from API)
  useEffect(() => {
    if (autoScrollPage && numPages && pdfFile && pdfDisplayRef.current) {
      const attemptScroll = (): boolean => {
        const pageElement = pageRefs.current[autoScrollPage];
        if (pageElement) {
          const container = pdfDisplayRef.current;
          if (container) {
            const pageTop = pageElement.offsetTop;
            container.scrollTo({
              top: pageTop - 20,
              behavior: 'smooth'
            });
            setAutoScrollPage(null);
            return true;
          }
        }
        return false;
      };

      if (!attemptScroll()) {
        // Retry with delays
        [300, 600, 1000, 1500, 2000].forEach((delay) => {
          setTimeout(() => {
            if (autoScrollPage) {
              attemptScroll();
            }
          }, delay);
        });
      }
    }
  }, [autoScrollPage, numPages, pdfFile]);

  const onDocumentLoadSuccess = useCallback(({ numPages }: { numPages: number }) => {
    setNumPages(numPages);
    
    // Auto-scroll to the page if one was requested (from API)
    if (autoScrollPage && autoScrollPage >= 1 && autoScrollPage <= numPages && pdfDisplayRef.current) {
      // The useEffect will handle the scrolling when pages are rendered
    }
  }, [autoScrollPage]);

  // Parse markdown-style bold text (**text**)
  const parseBoldText = useCallback((text: string): React.ReactNode => {
    const parts = text.split(/(\*\*.*?\*\*)/g);
    return parts.map((part, index) => {
      if (part.startsWith('**') && part.endsWith('**') && part.length > 4) {
        const boldText = part.slice(2, -2);
        return <strong key={index}>{boldText}</strong>;
      }
      return <span key={index}>{part}</span>;
    });
  }, []);

  // Handle reference link click
  const handleReferenceClick = useCallback((pageNum: number) => {
    const targetPage = pageNum && pageNum >= 1 ? pageNum : 1;
    
    const scrollToPage = (): boolean => {
      const pageElement = pageRefs.current[targetPage];
      const container = pdfDisplayRef.current;
      
      if (pageElement && container) {
        const pageTop = pageElement.offsetTop;
        container.scrollTo({
          top: pageTop - 20,
          behavior: 'smooth'
        });
        return true;
      } else if (container) {
        container.scrollTop = 0;
        return false;
      }
      return false;
    };

    if (!scrollToPage()) {
      [100, 300, 600, 1000].forEach((delay) => {
        setTimeout(scrollToPage, delay);
      });
    }
  }, []);

  const handleSendMessage = async (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    if (inputMessage.trim() && !isLoading) {
      const userMessage = inputMessage.trim();
      const newMessage: Message = {
        id: messages.length + 1,
        text: userMessage,
        sender: 'user'
      };
      setMessages(prev => [...prev, newMessage]);
      setInputMessage('');
      setIsLoading(true);

      try {
        const response = await fetch(`${API_BASE_URL}/ask`, {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
          },
          body: JSON.stringify({
            message: userMessage,
            history: chatHistory,
            current_pdf_html: null
          })
        });

        if (!response.ok) {
          throw new Error(`HTTP error! status: ${response.status}`);
        }

        const data: ApiResponse = await response.json();
        const outputs: ApiOutputs = data.outputs;

        const updatedHistory: ChatHistoryMessage[] = outputs.history || [];
        setChatHistory(updatedHistory);

        const lastAssistantMsg = updatedHistory
          .filter(msg => msg.role === 'assistant')
          .slice(-1)[0];

        if (lastAssistantMsg) {
          let refs: Reference[] = outputs.references || [];
          
          // Fallback: If references not in API response but are in message text, extract them
          if (refs.length === 0 && lastAssistantMsg.content) {
            const refPattern = /(?:^|\n)\s*[-•]?\s*(?:Ref\s+(\d+)[\s–—]*page\s+(\d+)|Ref\s+(\d+))/gi;
            const matches: Reference[] = [];
            let match: RegExpExecArray | null;
            
            while ((match = refPattern.exec(lastAssistantMsg.content)) !== null) {
              const refNum = match[1] || match[3];
              const pageNum = match[2];
              
              if (pageNum) {
                const page = parseInt(pageNum, 10);
                if (page >= 1) {
                  matches.push({
                    label: `Ref ${refNum} – page ${pageNum}`,
                    page: page
                  });
                }
              }
            }
            
            if (matches.length > 0) {
              refs = matches;
              if (process.env.NODE_ENV === 'development') {
                console.log('Extracted references from message text:', refs);
              }
            }
          }
          
          if (process.env.NODE_ENV === 'development') {
            console.log('API Response outputs:', outputs);
            console.log('References from API:', outputs.references);
            console.log('Final references to use:', refs);
          }
          
          const botMessage: Message = {
            id: messages.length + 2,
            text: lastAssistantMsg.content,
            sender: 'bot',
            references: refs
          };
          
          setMessages(prev => [...prev, botMessage]);

          if (outputs.pdf_url) {
            setPdfFile(outputs.pdf_url);
          } else if (outputs.selected_year) {
            const pdfUrl = `${API_BASE_URL}/pdf/${outputs.selected_year}`;
            setPdfFile(pdfUrl);
            setSelectedYear(outputs.selected_year);
          }

          if (outputs.page_number || outputs.auto_scroll_page) {
            const targetPage = outputs.page_number || outputs.auto_scroll_page;
            if (targetPage && targetPage >= 1) {
              setAutoScrollPage(targetPage);
            }
          } else if (refs.length > 0 && refs[0].page) {
            setAutoScrollPage(refs[0].page);
          }
        }
      } catch (error) {
        if (process.env.NODE_ENV === 'development') {
          console.error('Error calling API:', error);
        }
        
        const errorMessage: Message = {
          id: messages.length + 2,
          text: 'Sorry, I encountered an error processing your request. Please try again or contact support if the issue persists.',
          sender: 'bot'
        };
        setMessages(prev => [...prev, errorMessage]);
      } finally {
        setIsLoading(false);
      }
    }
  };

  return (
    <div className="h-screen flex flex-col bg-gray-50">
      <header className="bg-white px-4 py-2 max-md:px-3 max-md:py-2 shadow-md flex items-center justify-center z-10">
        <img 
          src="/Bulwark_Health.png" 
          alt="Bulwark Health Logo" 
          className="h-[60px] max-md:h-10 w-auto object-contain"
        />
      </header>
      
      <div className="flex-1 flex gap-2 p-2 overflow-hidden max-md:flex-col">
        <div className="flex-1 flex flex-col min-w-0">
          <div className="bg-white rounded-xl shadow-lg flex flex-col h-full overflow-hidden">
            <div className="px-4 py-3 border-b border-gray-200 bg-gradient-to-r from-indigo-500 to-purple-600 text-white">
              <h2 className="text-xl font-semibold m-0">Chat Assistant</h2>
            </div>
            
            <div className="flex-1 overflow-y-auto p-3 flex flex-col gap-2 bg-gray-50 [&::-webkit-scrollbar]:w-2 [&::-webkit-scrollbar-track]:bg-gray-100 [&::-webkit-scrollbar-track]:rounded [&::-webkit-scrollbar-thumb]:bg-slate-300 [&::-webkit-scrollbar-thumb]:rounded hover:[&::-webkit-scrollbar-thumb]:bg-slate-400">
              {messages.map((message) => {
                const messageRefs = message.references || [];
                const messageText = message.text;
                
                return (
                  <div
                    key={message.id}
                    className={`flex flex-col max-w-[80%] animate-[fadeIn_0.3s_ease] ${message.sender === 'user' ? 'self-end' : 'self-start'}`}
                  >
                    <div className={`px-3.5 py-2.5 rounded-xl text-[0.9375rem] leading-6 break-words ${
                      message.sender === 'user' 
                        ? 'bg-gradient-to-r from-indigo-500 to-purple-600 text-white rounded-br' 
                        : 'bg-white text-gray-700 border border-gray-200 rounded-bl shadow-sm whitespace-pre-wrap'
                    }`}>
                      {parseBoldText(messageText)}
                    </div>
                    {message.sender === 'bot' && messageRefs && messageRefs.length > 0 ? (
                      <div className="mt-3 pt-3 border-t border-gray-200 flex flex-wrap gap-2 items-center">
                        <div className="text-xs text-gray-500 font-semibold uppercase tracking-wide mr-1">References:</div>
                        {messageRefs.map((ref, idx) => {
                          if (!ref || !ref.page) {
                            if (process.env.NODE_ENV === 'development') {
                              console.warn(`Reference ${idx} missing page:`, ref);
                            }
                            return null;
                          }
                          return (
                            <button
                              key={`ref-${message.id}-${idx}`}
                              className="bg-gradient-to-r from-indigo-500 to-purple-600 text-white border-none px-4 py-2 rounded-lg cursor-pointer text-sm font-medium transition-all duration-200 inline-flex items-center gap-1 shadow-md hover:-translate-y-0.5 hover:shadow-lg hover:bg-gradient-to-r hover:from-purple-600 hover:to-indigo-500 active:translate-y-0 active:shadow-md"
                              onClick={() => handleReferenceClick(ref.page)}
                              title={`Go to page ${ref.page}`}
                            >
                              <span>📄</span>
                              Ref {idx + 1}
                            </button>
                          );
                        })}
                      </div>
                    ) : null}
                  </div>
                );
              })}
              {isLoading && (
                <div className="flex max-w-[80%] self-start animate-[fadeIn_0.3s_ease]">
                  <div className="px-3.5 py-2.5 rounded-xl text-[0.9375rem] leading-6 bg-white text-gray-700 border border-gray-200 rounded-bl shadow-sm">
                    <span className="text-gray-500 italic after:content-['...'] after:animate-[dots_1.5s_steps(4,end)_infinite]">Thinking</span>
                  </div>
                </div>
              )}
              <div ref={messagesEndRef} />
            </div>
            
            <form className="flex px-4 py-3 border-t border-gray-200 bg-white gap-2" onSubmit={handleSendMessage}>
              <input
                type="text"
                value={inputMessage}
                onChange={(e) => setInputMessage(e.target.value)}
                placeholder="Ask about ICD-10-CM coding..."
                className="flex-1 px-3 py-2.5 border border-gray-300 rounded-lg text-[0.9375rem] outline-none transition-colors focus:border-indigo-500 focus:ring-4 focus:ring-indigo-100 disabled:bg-gray-100 disabled:cursor-not-allowed"
                disabled={isLoading}
              />
              <button 
                type="submit" 
                className="bg-gradient-to-r from-indigo-500 to-purple-600 text-white border-none rounded-lg px-4 py-2.5 cursor-pointer flex items-center justify-center transition-all duration-300 hover:-translate-y-0.5 hover:shadow-lg active:translate-y-0 disabled:opacity-60 disabled:cursor-not-allowed disabled:transform-none" 
                disabled={isLoading}
              >
                <svg
                  width="20"
                  height="20"
                  viewBox="0 0 24 24"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="2"
                >
                  <line x1="22" y1="2" x2="11" y2="13" />
                  <polygon points="22 2 15 22 11 13 2 9 22 2" />
                </svg>
              </button>
            </form>
          </div>
        </div>

        <div className="flex-1 flex flex-col min-w-0">
          <div className="bg-white rounded-xl shadow-lg flex flex-col h-full overflow-hidden">
            <div className="p-2 border-b border-gray-200 flex items-center gap-2 flex-wrap bg-gray-50">
              {selectedYear && (
                <span className="bg-gradient-to-r from-indigo-500 to-purple-600 text-white px-3 py-1.5 rounded-md text-sm font-semibold">ICD-10-CM {selectedYear}</span>
              )}
              {pdfFile && numPages && (
                <span className="text-sm text-gray-500 font-medium">{numPages} pages</span>
              )}
            </div>
            
            <div className="flex-1 overflow-y-auto overflow-x-hidden p-3 flex flex-col items-center bg-gray-100 [&::-webkit-scrollbar]:w-2 [&::-webkit-scrollbar-track]:bg-gray-100 [&::-webkit-scrollbar-track]:rounded [&::-webkit-scrollbar-thumb]:bg-slate-300 [&::-webkit-scrollbar-thumb]:rounded hover:[&::-webkit-scrollbar-thumb]:bg-slate-400" ref={pdfDisplayRef}>
              {pdfFile ? (
                <Document
                  file={pdfFile}
                  onLoadSuccess={onDocumentLoadSuccess}
                  onLoadError={(error) => {
                    if (process.env.NODE_ENV === 'development') {
                      console.error('PDF load error:', error);
                      console.error('PDF URL:', pdfFile);
                    }
                  }}
                  loading={<div className="p-4 text-center text-gray-500">Loading PDF...</div>}
                  error={
                    <div className="p-4 text-center text-red-500">
                      Error loading PDF. Please check:
                      <ul className="mt-2 pl-6">
                        <li>Backend server is running on {API_BASE_URL}</li>
                        <li>PDF URL: {pdfFile}</li>
                        <li>Check browser console for details</li>
                      </ul>
                    </div>
                  }
                  options={pdfOptions}
                >
                  {Array.from(new Array(numPages), (el, index) => (
                    <div
                      key={`page_${index + 1}`}
                      ref={(el) => {
                        if (el) {
                          pageRefs.current[index + 1] = el;
                        }
                      }}
                      className="mb-4 flex justify-center"
                    >
                      <Page
                        pageNumber={index + 1}
                        renderTextLayer={true}
                        renderAnnotationLayer={true}
                        className="shadow-lg rounded bg-white max-w-full h-auto"
                        width={Math.min((pdfDisplayRef.current?.clientWidth ?? 800) - 40, 1200)}
                      />
                    </div>
                  ))}
                </Document>
              ) : (
                <div className="w-full h-full flex items-center justify-center">
                  <div className="text-center text-gray-400">
                    <svg
                      width="80"
                      height="80"
                      viewBox="0 0 24 24"
                      fill="none"
                      stroke="currentColor"
                      strokeWidth="2"
                      className="mx-auto mb-2 text-gray-300"
                    >
                      <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" />
                      <polyline points="14 2 14 8 20 8" />
                      <line x1="16" y1="13" x2="8" y2="13" />
                      <line x1="16" y1="17" x2="8" y2="17" />
                      <polyline points="10 9 9 9 8 9" />
                    </svg>
                    <p className="text-base text-gray-500">Ask a question to load the PDF manual</p>
                  </div>
                </div>
              )}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};

export default App;

