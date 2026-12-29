import QRCode from 'qrcode';
import { useEffect, useState } from 'react';
import { toast } from 'sonner';

import { Button } from '@/components/ui/button';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';

import type { IssuedCode, IssuedCodes } from './codes';
import { SLIP_LANGUAGES, type SlipLanguage, slipPage } from './slip';
import { fmtPhone } from './logic';

function CopyButton({ text, label, className }: { text: string; label: string; className?: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <Button
      variant="outline"
      size="sm"
      className={className}
      onClick={async () => {
        try {
          await navigator.clipboard.writeText(text);
          setCopied(true);
          setTimeout(() => setCopied(false), 1500);
        } catch {
          /* the code is on screen to read out */
        }
      }}
    >
      {copied ? 'Copied' : label}
    </Button>
  );
}

/**
 * A person's QR code: the family scans it with their phone's camera, and WhatsApp opens in a chat
 * with the chatbot, the code already typed in. Drawn here, from the link the server gave; nothing
 * is sent anywhere to make it.
 */
function QrCode({ url, name }: { url: string; name: string }) {
  const [svg, setSvg] = useState('');
  useEffect(() => {
    let live = true;
    void QRCode.toString(url, { type: 'svg', margin: 1, errorCorrectionLevel: 'M' }).then((s) => {
      if (live) setSvg(s);
    });
    return () => {
      live = false;
    };
  }, [url]);
  return (
    <figure className="mx-auto flex flex-col items-center gap-1">
      <div
        role="img"
        aria-label={`QR code for ${name || 'this'} code`}
        className="size-44 [&>svg]:size-full"
        dangerouslySetInnerHTML={{ __html: svg }}
      />
      <figcaption className="text-muted-foreground text-xs">
        Scan with the phone&apos;s camera to open WhatsApp
      </figcaption>
    </figure>
  );
}

async function printSlips(codes: IssuedCode[], hours: number, language: SlipLanguage): Promise<void> {
  const page = await slipPage(codes, hours, language);
  // Printed from a hidden frame on this page: no pop-up to be blocked, and no script in the slip
  // (the page's security policy allows none there).
  const frame = Object.assign(document.createElement('iframe'), { srcdoc: page, title: 'Code slip' });
  frame.style.cssText = 'position:fixed;right:0;bottom:0;width:0;height:0;border:0';
  await new Promise<void>((done) => {
    frame.onload = () => done();
    document.body.append(frame);
  });
  frame.contentWindow?.focus();
  frame.contentWindow?.print();
  setTimeout(() => frame.remove(), 60_000);
}

/**
 * The one-time codes, shown once: they are not stored as themselves and cannot be shown
 * again, so they are gone from the page as soon as this closes.
 */
export function CodesDialog({
  issued,
  onDone,
  onAnother,
}: {
  issued: IssuedCodes | null;
  onDone: () => void;
  /** After registering a family: straight on to the next one. */
  onAnother?: () => void;
}) {
  const codes = issued?.codes ?? [];
  const warnings = issued?.warnings ?? [];
  // With codes for more than one chatbot, each says which it opens.
  const several = new Set(codes.map((c) => c.chatbot)).size > 1;
  const only = codes.length === 1 ? codes[0] : undefined;
  const [slipLanguage, setSlipLanguage] = useState<SlipLanguage>('ur');
  return (
    <Dialog open={issued !== null} onOpenChange={(open) => !open && onDone()}>
      <DialogContent
        className="text-center sm:max-w-[420px]"
        // A code must not vanish by a stray click outside: only Done (or Escape) closes it.
        onInteractOutside={(e) => e.preventDefault()}
      >
        <DialogHeader className="text-center sm:text-center">
          <DialogTitle>{issued?.title ?? 'Code for the family'}</DialogTitle>
        </DialogHeader>
        <ul className="grid gap-2">
          {codes.map((c) => (
            <li
              key={c.code}
              className="flex flex-wrap items-center gap-3 rounded-lg border px-3 py-2 text-left"
            >
              <span>
                {c.name ? (
                  <>
                    <b>{c.name}</b>
                    <span className="text-muted-foreground ml-1.5 text-xs">{fmtPhone(c.phone)}</span>
                  </>
                ) : (
                  <>
                    <b>{fmtPhone(c.phone)}</b>
                    {c.relation && <span className="text-muted-foreground ml-1.5 text-xs">{c.relation}</span>}
                  </>
                )}
                {several && <span className="text-muted-foreground block text-xs">{c.chatbot}</span>}
              </span>
              <span
                className="ml-auto font-mono font-bold tracking-[.18em]"
                style={{ fontSize: codes.length > 1 ? 28 : 40 }}
                aria-label={`Code ${c.code.split('').join(' ')}`}
              >
                {c.code}
              </span>
              {codes.length > 1 && <CopyButton text={c.code} label="Copy" />}
              {c.qr_url && (
                <div className="basis-full">
                  <QrCode url={c.qr_url} name={c.name} />
                </div>
              )}
            </li>
          ))}
        </ul>
        <DialogDescription className="text-[13.5px]">
          Valid once, for {issued?.hours} hours.
        </DialogDescription>
        {warnings.length > 0 && <p className="text-warning text-[13px]">{warnings.join(' ')}</p>}
        {/* Wraps: four buttons in one row were wider than the popup and pushed the code card
            out past its edge. */}
        <DialogFooter className="flex-wrap justify-center sm:justify-center">
          {only && <CopyButton text={only.code} label="Copy code" />}
          {codes.length > 0 && (
            <span className="inline-flex">
              <Button
                variant="outline"
                className="rounded-r-none"
                onClick={() =>
                  printSlips(codes, issued?.hours ?? 24, slipLanguage).catch((e: unknown) =>
                    toast.error((e as Error).message),
                  )
                }
              >
                Print slip{codes.length > 1 ? 's' : ''}
              </Button>
              <Select value={slipLanguage} onValueChange={(v) => setSlipLanguage(v as SlipLanguage)}>
                <SelectTrigger
                  className="-ml-px w-auto rounded-l-none"
                  aria-label="Slip language, under the English"
                >
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {Object.entries(SLIP_LANGUAGES).map(([id, l]) => (
                    <SelectItem key={id} value={id}>
                      + {l.label}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </span>
          )}
          {onAnother && (
            <Button variant="outline" onClick={onAnother}>
              Register another family
            </Button>
          )}
          <Button onClick={onDone}>Done</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
