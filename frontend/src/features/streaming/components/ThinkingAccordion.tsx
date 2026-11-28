import { useState } from 'react';
import { Sparkles, ChevronDown, ChevronRight } from 'lucide-react';

interface ThinkingAccordionProps {
  thinking: string;
}

export function ThinkingAccordion({ thinking }: ThinkingAccordionProps) {
  const [isOpen, setIsOpen] = useState(true);

  if (!thinking) return null;

  return (
    <div className="border border-indigo-500/20 bg-indigo-950/20 rounded-lg overflow-hidden">
      <button
        type="button"
        onClick={() => setIsOpen(!isOpen)}
        className="w-full px-3.5 py-2 flex items-center justify-between text-xs text-indigo-300 bg-indigo-950/40 hover:bg-indigo-950/60 transition"
      >
        <span className="font-medium flex items-center gap-1.5">
          <Sparkles className="w-3.5 h-3.5 text-indigo-400" />
          Internal Reasoning Tokens (CoT / Thinking)
        </span>
        {isOpen ? <ChevronDown className="w-3.5 h-3.5" /> : <ChevronRight className="w-3.5 h-3.5" />}
      </button>
      {isOpen && (
        <div className="p-3 text-xs text-indigo-200 font-mono whitespace-pre-wrap leading-relaxed max-h-48 overflow-y-auto">
          {thinking}
        </div>
      )}
    </div>
  );
}
