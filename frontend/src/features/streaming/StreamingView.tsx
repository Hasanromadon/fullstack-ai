import { useState } from 'react';
import { Play, Square, Sparkles, ChevronDown, ChevronRight, Copy, Check, RotateCcw, Zap } from 'lucide-react';
import { useStreaming } from './hooks/useStreaming';
import { ThinkingAccordion } from './components/ThinkingAccordion';
import { MetricPills } from './components/MetricPills';
import { Card } from '../../components/common/Card';
import { Button } from '../../components/common/Button';

export function StreamingView() {
  const [prompt, setPrompt] = useState(
    'Jelaskan konsep Vector Database dan Re-Ranking dalam arsitektur RAG modern secara ringkas dan analogis.'
  );
  const [systemPrompt, setSystemPrompt] = useState(
    'Anda adalah AI Enterprise Architect senior yang berpengalaman dalam LLM inference engine dan database vector.'
  );
  const [showSystem, setShowSystem] = useState(false);
  const [copied, setCopied] = useState(false);

  const {
    tokens,
    thinking,
    isStreaming,
    ttft,
    totalMs,
    error,
    startStream,
    stopStream,
    reset,
  } = useStreaming();

  const handleStart = () => {
    startStream(prompt, systemPrompt);
  };

  const handleCopy = () => {
    navigator.clipboard.writeText(tokens);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  const tokenCount = tokens.split(/\s+/).filter(Boolean).length;

  return (
    <div className="space-y-6">
      {/* Configuration Card */}
      <Card
        header={
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2.5">
              <div className="w-7 h-7 rounded-lg bg-amber-500/10 border border-amber-500/20 flex items-center justify-center text-amber-400">
                <Zap className="w-4 h-4" />
              </div>
              <div>
                <h2 className="text-sm font-semibold text-slate-200">
                  Pengujian Kecepatan Respons & Inferensi Token
                </h2>
                <p className="text-[10px] text-slate-400">
                  Evaluasi Kecepatan Token Pertama (TTFT) & Streaming Real-Time
                </p>
              </div>
            </div>
            <div className="flex items-center gap-1.5 px-2 py-0.5 rounded-full bg-slate-950/60 border border-slate-800 text-[11px] text-slate-400">
              <span className="w-1.5 h-1.5 rounded-full bg-emerald-400 animate-pulse" />
              <span>Ultra-Low Latency Engine</span>
            </div>
          </div>
        }
      >
        <div className="space-y-4">
          {/* System Prompt Accordion */}
          <div className="border border-slate-800/80 rounded-xl overflow-hidden bg-slate-950/40">
            <button
              type="button"
              onClick={() => setShowSystem(!showSystem)}
              className="w-full px-4 py-2.5 flex items-center justify-between text-xs text-slate-400 hover:text-slate-200 hover:bg-slate-800/40 transition"
            >
              <span className="font-medium">Konfigurasi Persona Asisten (Opsional)</span>
              {showSystem ? <ChevronDown className="w-3.5 h-3.5" /> : <ChevronRight className="w-3.5 h-3.5" />}
            </button>
            {showSystem && (
              <div className="p-3 border-t border-slate-800/80 bg-slate-950/60">
                <textarea
                  value={systemPrompt}
                  onChange={(e) => setSystemPrompt(e.target.value)}
                  rows={2}
                  className="w-full bg-slate-900 border border-slate-800 rounded-lg p-2.5 text-xs text-slate-200 focus:outline-none focus:border-amber-500/50"
                  placeholder="Instruksi batas persona kerja..."
                />
              </div>
            )}
          </div>

          {/* Prompt Textarea */}
          <div>
            <label className="block text-xs font-medium text-slate-300 mb-1.5">
              Pertanyaan / Perintah Uji Streaming
            </label>
            <textarea
              value={prompt}
              onChange={(e) => setPrompt(e.target.value)}
              rows={3}
              disabled={isStreaming}
              className="w-full bg-slate-950 border border-slate-800 rounded-lg p-3 text-xs sm:text-sm text-slate-200 placeholder-slate-500 focus:outline-none focus:border-amber-500/50 transition disabled:opacity-60 leading-relaxed"
              placeholder="Tuliskan pertanyaan pengujian..."
            />
          </div>

          {/* Quick Presets */}
          <div className="space-y-1.5">
            <span className="text-[11px] font-medium text-slate-400 block">
              Contoh Pertanyaan Tolok Ukur:
            </span>
            <div className="flex flex-wrap items-center gap-2">
              {[
                'Arsitektur Keamanan Data On-Premise',
                'Peran Vektor Database & Re-ranking',
                'Strategi Pencegahan Halusinasi AI Enterprise',
              ].map((preset) => (
                <button
                  key={preset}
                  type="button"
                  onClick={() => setPrompt(preset)}
                  disabled={isStreaming}
                  className="text-xs px-3 py-1.5 rounded-lg bg-slate-950/70 hover:bg-slate-900 text-slate-300 hover:text-amber-300 border border-slate-800 hover:border-amber-500/40 transition disabled:opacity-50"
                >
                  {preset}
                </button>
              ))}
            </div>
          </div>

          {/* Actions & Metrics */}
          <div className="flex items-center justify-between pt-2 border-t border-slate-800/60">
            <div className="flex items-center gap-2">
              {!isStreaming ? (
                <Button
                  onClick={handleStart}
                  disabled={!prompt.trim()}
                  leftIcon={<Play className="w-3.5 h-3.5 fill-current" />}
                >
                  Mulai Pengujian Aliran Token
                </Button>
              ) : (
                <Button
                  variant="danger"
                  onClick={stopStream}
                  leftIcon={<Square className="w-3.5 h-3.5 fill-current" />}
                >
                  Hentikan Aliran
                </Button>
              )}

              {(tokens || thinking) && !isStreaming && (
                <Button variant="ghost" onClick={reset} leftIcon={<RotateCcw className="w-3.5 h-3.5" />}>
                  Reset
                </Button>
              )}
            </div>

            <MetricPills ttft={ttft} totalMs={totalMs} tokensCount={tokenCount} />
          </div>

          {error && (
            <div className="p-3 rounded-lg bg-rose-500/10 border border-rose-500/20 text-rose-300 text-xs">
              Terjadi kegagalan streaming: {error}
            </div>
          )}
        </div>
      </Card>

      {/* Streaming Results Display */}
      {(tokens || thinking || isStreaming) && (
        <Card
          header={
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <Sparkles className="w-4 h-4 text-amber-400" />
                <h3 className="text-sm font-semibold text-slate-200">
                  Hasil Aliran Teks & Penalaran
                </h3>
              </div>
              {tokens && (
                <button
                  type="button"
                  onClick={handleCopy}
                  className="flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 text-xs transition border border-slate-700"
                >
                  {copied ? <Check className="w-3.5 h-3.5 text-emerald-400" /> : <Copy className="w-3.5 h-3.5" />}
                  <span>{copied ? 'Tersalin' : 'Salin Teks'}</span>
                </button>
              )}
            </div>
          }
        >
          <div className="space-y-4">
            {/* Thinking Trace (DeepSeek / Qwen Reasoning Accordion) */}
            {thinking && <ThinkingAccordion thinking={thinking} />}

            {/* Generated Tokens Output */}
            <div className="p-4 rounded-xl bg-slate-950/80 border border-slate-800 text-xs sm:text-sm text-slate-200 leading-relaxed font-sans min-h-[120px] whitespace-pre-wrap selection:bg-amber-500/30">
              {tokens}
              {isStreaming && (
                <span className="inline-block w-2 h-4 ml-1 bg-amber-400 animate-pulse align-middle" />
              )}
            </div>
          </div>
        </Card>
      )}
    </div>
  );
}
