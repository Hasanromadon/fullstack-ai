import React from 'react';

interface CardProps {
  children: React.ReactNode;
  className?: string;
  header?: React.ReactNode;
}

export function Card({ children, className = '', header }: CardProps) {
  return (
    <div className={`bg-slate-900 border border-slate-800 rounded-xl overflow-hidden shadow-sm ${className}`}>
      {header && <div className="px-5 py-3.5 bg-slate-950/60 border-b border-slate-800">{header}</div>}
      <div className="p-5">{children}</div>
    </div>
  );
}
