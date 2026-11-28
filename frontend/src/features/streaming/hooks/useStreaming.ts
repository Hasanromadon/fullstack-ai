import { useState, useRef, useCallback } from 'react';
import { aiApi } from '../../../api/endpoints';
import type { StreamChunk } from '../../../types';

export function useStreaming() {
  const [tokens, setTokens] = useState('');
  const [thinking, setThinking] = useState('');
  const [isStreaming, setIsStreaming] = useState(false);
  const [ttft, setTtft] = useState<number | null>(null);
  const [totalMs, setTotalMs] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);

  const abortControllerRef = useRef<AbortController | null>(null);

  const startStream = useCallback(async (prompt: string, systemPrompt?: string) => {
    if (!prompt.trim() || isStreaming) return;

    setIsStreaming(true);
    setTokens('');
    setThinking('');
    setTtft(null);
    setTotalMs(null);
    setError(null);

    const controller = new AbortController();
    abortControllerRef.current = controller;

    try {
      await aiApi.stream(
        prompt,
        systemPrompt || undefined,
        (chunk: StreamChunk) => {
          if (chunk.ttft_ms && ttft === null) {
            setTtft(chunk.ttft_ms);
          }
          if (chunk.token) {
            setTokens((prev) => prev + chunk.token);
          }
          if (chunk.thinking) {
            setThinking((prev) => prev + chunk.thinking);
          }
          if (chunk.done && chunk.total_ms) {
            setTotalMs(chunk.total_ms);
          }
        },
        controller.signal
      );
    } catch (err: unknown) {
      if ((err as Error)?.name !== 'AbortError') {
        const msg = (err as Error)?.message || 'Streaming failed';
        setError(msg);
      }
    } finally {
      setIsStreaming(false);
      abortControllerRef.current = null;
    }
  }, [isStreaming, ttft]);

  const stopStream = useCallback(() => {
    if (abortControllerRef.current) {
      abortControllerRef.current.abort();
      setIsStreaming(false);
    }
  }, []);

  const reset = useCallback(() => {
    stopStream();
    setTokens('');
    setThinking('');
    setTtft(null);
    setTotalMs(null);
    setError(null);
  }, [stopStream]);

  return {
    tokens,
    thinking,
    isStreaming,
    ttft,
    totalMs,
    error,
    startStream,
    stopStream,
    reset,
  };
}
