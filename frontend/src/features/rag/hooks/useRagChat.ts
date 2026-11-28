import { useState, useCallback, useRef } from 'react';
import { ragApi } from '../../../api/endpoints';
import type { ChatMessage, SourceDocument } from '../../../types';

export function useRagChat() {
  const [sessionId, setSessionId] = useState<string>(
    () => `rag-sess-${Math.random().toString(36).substring(2, 9)}`
  );
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<Error | null>(null);

  const [messages, setMessages] = useState<ChatMessage[]>(() => [
    {
      id: 'welcome',
      sender: 'assistant',
      text: 'Halo! Saya asisten dokumen Anda. Unggah dokumen lewat Katalog Dokumen, lalu ajukan pertanyaan. Jawaban disertai rujukan halaman, dan saya menolak menjawab bila bukti di dokumen tidak cukup.',
      timestamp: '09:00',
    },
  ]);

  const abortControllerRef = useRef<AbortController | null>(null);

  const sendMessage = useCallback(
    async (question: string) => {
      if (!question.trim() || isLoading) return;

      setError(null);

      const timestamp = new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
      const userMsg: ChatMessage = {
        id: `user-${Date.now()}`,
        sender: 'user',
        text: question,
        timestamp,
      };

      const assistantMsgId = `asst-${Date.now()}`;
      const assistantMsgPlaceholder: ChatMessage = {
        id: assistantMsgId,
        sender: 'assistant',
        text: '',
        sources: [],
        status: 'Mencari arsip kebijakan resmi & memverifikasi fakta...',
        isStreaming: true,
        timestamp,
      };

      setMessages((prev) => [...prev, userMsg, assistantMsgPlaceholder]);
      setIsLoading(true);

      const controller = new AbortController();
      abortControllerRef.current = controller;

      let accumulatedText = '';
      let collectedSources: SourceDocument[] = [];
      let isCacheHit = false;
      let cacheLookupMs: number | undefined;

      try {
        await ragApi.stream(
          {
            question,
            session_id: sessionId,
            top_k: 3,
            candidate_k: 10,
          },
          (event) => {
            if (event.stage === 'status') {
              setMessages((prev) =>
                prev.map((msg) =>
                  msg.id === assistantMsgId ? { ...msg, status: event.message } : msg
                )
              );
            } else if (event.stage === 'sources') {
              collectedSources = event.sources || [];
              isCacheHit = event.cache_hit;
              setMessages((prev) =>
                prev.map((msg) =>
                  msg.id === assistantMsgId
                    ? {
                        ...msg,
                        sources: collectedSources,
                        cacheHit: isCacheHit,
                      }
                    : msg
                )
              );
            } else if (event.stage === 'token') {
              accumulatedText += event.token;
              if (isCacheHit && event.ttft_ms !== undefined) cacheLookupMs = event.ttft_ms;
              setMessages((prev) =>
                prev.map((msg) =>
                  msg.id === assistantMsgId
                    ? {
                        ...msg,
                        text: accumulatedText,
                        sources: collectedSources,
                        cacheHit: isCacheHit,
                        status: undefined,
                        isStreaming: true,
                      }
                    : msg
                )
              );
            } else if (event.stage === 'replace') {
              // Audit grounding pasca-generate mengoreksi/menolak jawaban yang sudah ter-stream.
              accumulatedText = event.answer;
              collectedSources = event.sources || [];
              setMessages((prev) =>
                prev.map((msg) =>
                  msg.id === assistantMsgId
                    ? { ...msg, text: accumulatedText, sources: collectedSources }
                    : msg
                )
              );
            } else if (event.stage === 'done') {
              setMessages((prev) =>
                prev.map((msg) =>
                  msg.id === assistantMsgId
                    ? {
                        ...msg,
                        text: accumulatedText || msg.text,
                        sources: collectedSources,
                        cacheHit: isCacheHit,
                        status: undefined,
                        isStreaming: false,
                        latency: {
                          total_ms: event.total_ms,
                          retrieval_ms: 0,
                          rerank_ms: 0,
                          llm_ms: 0,
                          cache_lookup_ms: isCacheHit ? (cacheLookupMs ?? event.total_ms) : undefined,
                        },
                      }
                    : msg
                )
              );
            }
          },
          controller.signal
        );
      } catch (err: unknown) {
        const fetchErr = err as Error;
        if (fetchErr.name !== 'AbortError') {
          setError(fetchErr);
          setMessages((prev) =>
            prev.map((msg) =>
              msg.id === assistantMsgId
                ? {
                    ...msg,
                    text: `⚠️ Maaf, terjadi kesalahan streaming: ${fetchErr.message || 'Koneksi terputus'}`,
                    status: undefined,
                    isStreaming: false,
                  }
                : msg
            )
          );
        }
      } finally {
        setIsLoading(false);
        abortControllerRef.current = null;
      }
    },
    [sessionId, isLoading]
  );

  const stopGenerating = useCallback(() => {
    if (abortControllerRef.current) {
      abortControllerRef.current.abort();
      setIsLoading(false);
    }
  }, []);

  const updateMessageFeedback = useCallback((messageId: string, rating: 'positive' | 'negative') => {
    setMessages((prev) =>
      prev.map((msg) =>
        msg.id === messageId ? { ...msg, feedbackSubmitted: rating } : msg
      )
    );
  }, []);

  const resetSession = useCallback(() => {
    if (abortControllerRef.current) {
      abortControllerRef.current.abort();
    }
    setSessionId(`rag-sess-${Math.random().toString(36).substring(2, 9)}`);
    setMessages([
      {
        id: `welcome-${Date.now()}`,
        sender: 'assistant',
        text: 'Sesi baru dimulai. Ada yang bisa saya bantu terkait dokumen internal perusahaan?',
        timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
      },
    ]);
  }, []);

  return {
    sessionId,
    messages,
    sendMessage,
    stopGenerating,
    isLoading,
    error,
    updateMessageFeedback,
    resetSession,
  };
}
