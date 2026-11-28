import React, { useState, useRef, useEffect } from 'react';
import {
  Send,
  User,
  ThumbsUp,
  ThumbsDown,
  Copy,
  Check,
  Shield,
  Search,
  Sparkles,
  ArrowUpRight,
  ArrowDown,
  Square,
} from 'lucide-react';
import type { ChatMessage } from '../../../types';
import { SourceCitationCard } from './SourceCitationCard';
import { FormattedMessage } from './FormattedMessage';
import { useFeedback } from '../hooks/useFeedback';
import { Badge } from '../../../components/common/Badge';
import { formatMs } from '../../../utils/formatters';

interface ChatFeedProps {
  messages: ChatMessage[];
  onSendMessage: (text: string) => void;
  onStopGenerating?: () => void;
  onUpdateFeedback: (id: string, rating: 'positive' | 'negative') => void;
  isLoading: boolean;
  sessionId: string;
}

const STARTER_SUGGESTIONS = [
  {
    title: 'Jatah Cuti Tahunan',
    query: 'Berapa jatah cuti tahunan karyawan tetap dan bagaimana syaratnya?',
    desc: 'Aturan hak cuti, masa kerja, dan mekanisme pengajuan',
  },
  {
    title: 'Plafon Klaim Kacamata',
    query: 'Bagaimana ketentuan dan batas maksimal plafon klaim kacamata?',
    desc: 'Batas biaya penggantian dan syarat kwitansi kacamata',
  },
  {
    title: 'Data UMK 2026',
    query: 'Berapa data UMK tahun 2026 dan daerah mana yang tertinggi?',
    desc: 'Daftar upah minimum kabupaten/kota terbaru dan perbandingannya',
  },
  {
    title: 'Fasilitas Kerja Remote (WFH)',
    query: 'Apakah tersedia tunjangan fasilitas kerja remote (WFH)?',
    desc: 'Aturan tunjangan internet, listrik, dan kuota kerja fleksibel',
  },
];

export function ChatFeed({
  messages,
  onSendMessage,
  onStopGenerating,
  onUpdateFeedback,
  isLoading,
  sessionId,
}: ChatFeedProps) {
  const [input, setInput] = useState('');
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [showScrollBottom, setShowScrollBottom] = useState(false);
  const scrollContainerRef = useRef<HTMLDivElement>(null);
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const messagesEndRef = useRef<HTMLDivElement>(null);
  const feedbackMutation = useFeedback();

  const handleScrollToBottomClick = () => {
    setShowScrollBottom(false);
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  };

  useEffect(() => {
    if (!showScrollBottom) {
      messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
    }
  }, [messages, isLoading, showScrollBottom]);

  const handleScroll = () => {
    if (scrollContainerRef.current) {
      const { scrollTop, scrollHeight, clientHeight } = scrollContainerRef.current;
      const isScrolledUp = scrollHeight - scrollTop - clientHeight > 150;
      setShowScrollBottom(isScrolledUp);
    }
  };

  // Auto-resize textarea based on content
  useEffect(() => {
    if (textareaRef.current) {
      textareaRef.current.style.height = 'auto';
      const scrollHeight = textareaRef.current.scrollHeight;
      textareaRef.current.style.height = `${Math.min(scrollHeight, 120)}px`;
    }
  }, [input]);

  const handleSubmit = (e?: React.FormEvent) => {
    if (e) e.preventDefault();
    if (!input.trim() || isLoading) return;
    onSendMessage(input.trim());
    setInput('');
    if (textareaRef.current) {
      textareaRef.current.style.height = 'auto';
    }
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      handleSubmit();
    }
  };

  const handleCopy = (msgId: string, text: string) => {
    navigator.clipboard.writeText(text);
    setCopiedId(msgId);
    setTimeout(() => {
      setCopiedId(null);
    }, 2000);
  };

  const handleFeedback = (msg: ChatMessage, rating: 'positive' | 'negative') => {
    if (msg.feedbackSubmitted) return;
    onUpdateFeedback(msg.id, rating);
    feedbackMutation.mutate({
      query: messages[messages.findIndex((m) => m.id === msg.id) - 1]?.text || 'RAG Query',
      answer: msg.text,
      rating,
      sessionId,
    });
  };

  return (
    <div className="flex flex-col h-[650px] bg-slate-900 border border-slate-800 rounded-xl overflow-hidden shadow-sm relative">
      {/* Floating Scroll-to-Bottom Button */}
      {showScrollBottom && (
        <button
          type="button"
          onClick={handleScrollToBottomClick}
          className="absolute bottom-20 right-6 z-20 px-3 py-1.5 rounded-full bg-slate-800/95 border border-slate-700/80 text-slate-200 text-xs shadow-xl shadow-slate-950/40 flex items-center gap-1.5 hover:bg-slate-700 hover:text-white transition backdrop-blur-md animate-bounce"
          title="Gulir ke pesan terbaru"
        >
          <ArrowDown className="w-3.5 h-3.5 text-amber-400" />
          <span className="font-medium text-[11px]">Pesan Terbaru</span>
        </button>
      )}

      {/* Messages Scroll Area */}
      <div
        ref={scrollContainerRef}
        onScroll={handleScroll}
        className="flex-1 overflow-y-auto p-4 space-y-5"
      >
        {messages.map((msg) => {
          const isUser = msg.sender === 'user';
          const isCopied = copiedId === msg.id;

          return (
            <div
              key={msg.id}
              className={`flex gap-3 max-w-[88%] ${
                isUser ? 'ml-auto flex-row-reverse' : 'mr-auto'
              }`}
            >
              {/* Enterprise Persona Badge */}
              <div
                className={`w-7 h-7 rounded-lg shrink-0 flex items-center justify-center text-xs font-semibold ${
                  isUser
                    ? 'bg-amber-500/20 border border-amber-500/40 text-amber-300'
                    : 'bg-indigo-600/20 border border-indigo-500/40 text-indigo-300'
                }`}
                title={isUser ? 'Pengguna' : 'Asisten Pengetahuan Resmi'}
              >
                {isUser ? <User className="w-3.5 h-3.5" /> : <Shield className="w-3.5 h-3.5" />}
              </div>

              {/* Message Content Bubble */}
              <div
                className={`rounded-xl p-4 space-y-3 text-xs leading-relaxed ${
                  isUser
                    ? 'bg-amber-500/10 border border-amber-500/20 text-slate-100 font-medium'
                    : 'bg-slate-950/80 border border-slate-800 text-slate-200'
                }`}
              >
                {/* Text Formatting */}
                {isUser ? (
                  <div className="whitespace-pre-wrap">{msg.text}</div>
                ) : !msg.text ? (
                  <div className="space-y-2 py-0.5 text-xs text-slate-400">
                    <div className="flex items-center gap-2">
                      <Search className="w-3.5 h-3.5 text-amber-400 animate-spin" />
                      <span className="font-medium text-slate-300">
                        {msg.status || 'Mencari arsip kebijakan resmi & memverifikasi fakta...'}
                      </span>
                    </div>
                    <div className="h-1.5 w-48 bg-slate-900 rounded-full overflow-hidden">
                      <div className="h-full bg-gradient-to-r from-amber-500 to-indigo-500 rounded-full animate-pulse w-3/4" />
                    </div>
                  </div>
                ) : (
                  <FormattedMessage content={msg.text} />
                )}

                {/* Sources Card for Assistant */}
                {!isUser && msg.sources && msg.sources.length > 0 && (
                  <SourceCitationCard sources={msg.sources} />
                )}

                {/* Action Toolbar for Assistant: Copy, Telemetry & Feedback */}
                {!isUser && Boolean(msg.text) && !msg.isStreaming && (
                  <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-slate-800/80 text-[10px]">
                    {/* Execution Trust Indicator */}
                    <div className="flex items-center gap-1.5 text-slate-500">
                      {msg.cacheHit ? (
                        <Badge variant="emerald" dot>
                          Semantic Cache ({formatMs(msg.latency?.cache_lookup_ms)})
                        </Badge>
                      ) : (
                        msg.latency?.total_ms !== undefined && (
                          <span className="font-mono text-slate-500">
                            Waktu respons: {formatMs(msg.latency.total_ms)}
                          </span>
                        )
                      )}
                    </div>

                    {/* Actions: Copy & Feedback */}
                    <div className="flex items-center gap-1.5 ml-auto">
                      {/* Copy Button */}
                      <button
                        type="button"
                        onClick={() => handleCopy(msg.id, msg.text)}
                        className={`flex items-center gap-1 px-2 py-0.5 rounded text-[11px] transition border ${
                          isCopied
                            ? 'bg-emerald-500/10 border-emerald-500/30 text-emerald-400'
                            : 'bg-slate-900 border-slate-800 text-slate-400 hover:text-slate-200 hover:border-slate-700'
                        }`}
                        title="Salin jawaban lengkap"
                      >
                        {isCopied ? (
                          <>
                            <Check className="w-3 h-3 text-emerald-400" />
                            <span>Tersalin</span>
                          </>
                        ) : (
                          <>
                            <Copy className="w-3 h-3" />
                            <span>Salin</span>
                          </>
                        )}
                      </button>

                      {/* Feedback Buttons */}
                      <div className="flex items-center gap-0.5 pl-1 border-l border-slate-800">
                        <button
                          type="button"
                          onClick={() => handleFeedback(msg, 'positive')}
                          disabled={!!msg.feedbackSubmitted}
                          className={`p-1 rounded transition ${
                            msg.feedbackSubmitted === 'positive'
                              ? 'text-emerald-400 bg-emerald-500/10'
                              : 'text-slate-500 hover:text-slate-300'
                          }`}
                          title="Jawaban akurat & relevan"
                        >
                          <ThumbsUp className="w-3.5 h-3.5" />
                        </button>
                        <button
                          type="button"
                          onClick={() => handleFeedback(msg, 'negative')}
                          disabled={!!msg.feedbackSubmitted}
                          className={`p-1 rounded transition ${
                            msg.feedbackSubmitted === 'negative'
                              ? 'text-rose-400 bg-rose-500/10'
                              : 'text-slate-500 hover:text-slate-300'
                          }`}
                          title="Kurang akurat atau tidak lengkap"
                        >
                          <ThumbsDown className="w-3.5 h-3.5" />
                        </button>
                      </div>
                    </div>
                  </div>
                )}
              </div>
            </div>
          );
        })}

        {/* Starter Suggestion Cards (Auto-hidden after conversation begins) */}
        {messages.length <= 1 && (
          <div className="py-4 space-y-3 max-w-xl mx-auto pt-2">
            <div className="flex items-center gap-1.5 text-[11px] font-semibold text-slate-400">
              <Sparkles className="w-3.5 h-3.5 text-amber-400" />
              <span>Contoh Topik & Pertanyaan Populer:</span>
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
              {STARTER_SUGGESTIONS.map((item) => (
                <button
                  key={item.query}
                  type="button"
                  onClick={() => onSendMessage(item.query)}
                  disabled={isLoading}
                  className="p-3 rounded-xl bg-slate-950/70 border border-slate-800 hover:border-amber-500/40 hover:bg-slate-900/90 transition text-left group flex flex-col justify-between space-y-1.5 cursor-pointer disabled:opacity-50"
                >
                  <div className="flex items-center justify-between w-full">
                    <span className="font-semibold text-slate-200 text-xs group-hover:text-amber-300 transition">
                      {item.title}
                    </span>
                    <ArrowUpRight className="w-3.5 h-3.5 text-slate-500 group-hover:text-amber-400 group-hover:translate-x-0.5 group-hover:-translate-y-0.5 transition shrink-0 ml-1" />
                  </div>
                  <p className="text-[10px] text-slate-500 line-clamp-1">{item.desc}</p>
                </button>
              ))}
            </div>
          </div>
        )}

        <div ref={messagesEndRef} />
      </div>

      {/* Multiline Input Bar with Keyboard Hints & Stop Generating Button */}
      <div className="p-3 bg-slate-950/90 border-t border-slate-800 space-y-1.5">
        <form onSubmit={handleSubmit} className="flex items-end gap-2">
          <textarea
            ref={textareaRef}
            rows={1}
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={handleKeyDown}
            disabled={isLoading}
            placeholder="Tanyakan regulasi resmi, UMK, cuti, reimbursement, tunjangan..."
            className="flex-1 bg-slate-900 border border-slate-800 rounded-lg px-3.5 py-2.5 text-xs text-slate-200 placeholder-slate-500 focus:outline-none focus:border-amber-500/50 disabled:opacity-50 transition resize-none leading-relaxed"
          />

          {isLoading ? (
            <button
              type="button"
              onClick={onStopGenerating}
              className="px-4 py-2.5 rounded-lg bg-rose-500/20 border border-rose-500/40 hover:bg-rose-500/30 text-rose-300 font-semibold text-xs transition flex items-center gap-1.5 shrink-0 h-[38px] shadow-sm shadow-rose-500/10 cursor-pointer"
              title="Hentikan respons asisten"
            >
              <Square className="w-3.5 h-3.5 fill-current" />
              <span>Hentikan</span>
            </button>
          ) : (
            <button
              type="submit"
              disabled={!input.trim()}
              className="px-4 py-2.5 rounded-lg bg-amber-500 hover:bg-amber-400 text-slate-950 font-semibold text-xs transition disabled:opacity-50 shadow-md shadow-amber-500/10 flex items-center gap-1.5 shrink-0 h-[38px] cursor-pointer"
            >
              <Send className="w-3.5 h-3.5" />
              <span>Kirim</span>
            </button>
          )}
        </form>

        <div className="flex items-center justify-between px-1 text-[10px] text-slate-500">
          <span>
            Tekan <kbd className="px-1 py-0.5 rounded bg-slate-900 border border-slate-800 font-mono text-[9px] text-slate-400">Enter ↵</kbd> untuk kirim, <kbd className="px-1 py-0.5 rounded bg-slate-900 border border-slate-800 font-mono text-[9px] text-slate-400">Shift + Enter</kbd> baris baru
          </span>
          <span className="hidden sm:inline">Pencarian terenkripsi & data dokumen tersimpan lokal</span>
        </div>
      </div>
    </div>
  );
}
