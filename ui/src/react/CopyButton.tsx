/** Copy a text (a remedy prompt) to the clipboard, and say so on the button for a moment. */
import { Check, Copy } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { Button } from './Button';

const SHOWN_MS = 1600;

async function copy(text: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    const ta = document.createElement('textarea');
    ta.value = text;
    ta.setAttribute('readonly', '');
    ta.style.position = 'fixed';
    ta.style.opacity = '0';
    document.body.appendChild(ta);
    ta.select();
    const ok = document.execCommand('copy');
    ta.remove();
    return ok;
  }
}

export function CopyButton({ text, label = 'Copy prompt' }: { text: string; label?: string }) {
  const [state, setState] = useState<'idle' | 'done' | 'failed'>('idle');
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  useEffect(() => () => clearTimeout(timer.current), []);
  return (
    <Button
      variant="quiet"
      icon={state === 'done' ? <Check size={16} aria-hidden /> : <Copy size={16} aria-hidden />}
      label={label}
      showLabel
      onClick={async () => {
        const ok = await copy(text);
        setState(ok ? 'done' : 'failed');
        clearTimeout(timer.current);
        timer.current = setTimeout(() => setState('idle'), SHOWN_MS);
      }}
    >
      {state === 'done' ? 'Copied' : state === 'failed' ? 'Copy failed: select the text' : label}
    </Button>
  );
}
