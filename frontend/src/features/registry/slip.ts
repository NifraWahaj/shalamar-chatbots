import QRCode from 'qrcode';

import type { IssuedCode } from './codes';

function esc(t: string): string {
  return t.replace(/[&<>"']/g, (ch) => `&#${ch.charCodeAt(0)};`);
}

/** The slip's words in the family's language, under the English (Urdu, or Punjabi in Shahmukhi). */
export const SLIP_LANGUAGES = {
  ur: {
    label: 'Urdu',
    index: 1,
    hospital: 'شالامار ہسپتال',
    for: (name: string) => `${name} کے لیے`,
    yourCode: 'آپ کا کوڈ',
    scan: 'فون کے کیمرے سے QR کوڈ اسکین کریں۔',
    opens: 'واٹس ایپ کوڈ لکھا ہوا کھلے گا۔ Send دبائیں۔',
    send: 'واٹس ایپ پر چیٹ بوٹ کو یہ کوڈ بھیجیں۔',
    answer: 'چیٹ بوٹ کے سوالوں کے جواب دیں۔',
    once: (hours: number) => `یہ کوڈ صرف ایک بار، ${hours} گھنٹوں کے اندر کام کرتا ہے۔`,
  },
  pa: {
    label: 'Punjabi',
    index: 2,
    hospital: 'شالامار ہسپتال',
    for: (name: string) => `${name} لئی`,
    yourCode: 'تہاڈا کوڈ',
    scan: 'فون دے کیمرے نال QR کوڈ اسکین کرو۔',
    opens: 'واٹس ایپ کوڈ لکھیا ہویا کھلے گا۔ Send دباؤ۔',
    send: 'واٹس ایپ تے چیٹ بوٹ نوں ایہہ کوڈ بھیجو۔',
    answer: 'چیٹ بوٹ دے سوالاں دے جواب دیو۔',
    once: (hours: number) => `ایہہ کوڈ صرف اک واری، ${hours} گھنٹیاں دے اندر کم کردا اے۔`,
  },
} as const;
export type SlipLanguage = keyof typeof SLIP_LANGUAGES;

/**
 * A slip to print and hand to the family: the hospital, whom it is for, the code in large print, its
 * QR code and three numbered steps, each in English with the family's language under it. Printed
 * from this page; nothing is sent anywhere.
 */
export async function slipPage(codes: IssuedCode[], hours: number, language: SlipLanguage): Promise<string> {
  const w = SLIP_LANGUAGES[language];
  // Each passage in the family's language says which it is (WCAG 3.1.2, language of parts), so a screen
  // reader does not read it with the page's English.
  const inLanguage = (text: string, lang: string) =>
    `<span class="rtl" lang="${lang}" dir="rtl">${esc(text)}</span>`;
  const two = (en: string, local: string) => `${esc(en)}${inLanguage(local, language)}`;
  const slips = await Promise.all(
    codes.map(async (c) => {
      const qr = c.qr_url
        ? await QRCode.toString(c.qr_url, { type: 'svg', margin: 1, errorCorrectionLevel: 'M' })
        : '';
      const line = c.slip_line[0] || c.chatbot;
      const local = c.slip_line[w.index] || c.slip_line[1] || '';
      const localLang = c.slip_line[w.index] ? language : 'ur'; // a chatbot with no Punjabi line has its Urdu
      const steps = qr
        ? [
            two("Scan the QR code with your phone's camera.", w.scan),
            two('WhatsApp opens with the code typed in. Press Send.', w.opens),
            two("Answer the chatbot's questions.", w.answer),
          ]
        : [
            two('Send this code to the chatbot on WhatsApp.', w.send),
            two("Answer the chatbot's questions.", w.answer),
          ];
      return `<section class="slip">
        <header>
          <h1>Shalamar Hospital${inLanguage(w.hospital, language)}</h1>
          <p class="sub">${esc(line)}${local ? inLanguage(local, localLang) : ''}</p>
        </header>
        ${c.name ? `<p class="child">${two(`For ${c.name}`, w.for(c.name))}</p>` : ''}
        <div class="codebox"><small>${two('Your code', w.yourCode)}</small><b>${esc(c.code)}</b></div>
        ${qr ? `<div class="qr">${qr}</div>` : ''}
        <ol>${steps.map((s, i) => `<li><i>${i + 1}</i><p>${s}</p></li>`).join('')}</ol>
        <footer>${two(`Works once, within ${hours} hours.`, w.once(hours))}</footer>
      </section>`;
    }),
  );
  return `<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Code slip</title>
    <style>
      @page{margin:8mm}
      body{font-family:Arial,sans-serif;margin:0;color:#111}
      .slip{width:90mm;margin:0 auto 6mm;border:1.5px solid #222;border-radius:4mm;overflow:hidden;page-break-after:always}
      header{background:#111;color:#fff;text-align:center;padding:3mm 4mm}
      h1{font-size:15pt;margin:0;line-height:1.2} .sub{margin:1mm 0 0;font-size:10pt;opacity:.85}
      .rtl{display:block;direction:rtl;unicode-bidi:isolate;font-size:1.05em;line-height:1.5}
      .child{text-align:center;font-size:12pt;font-weight:bold;margin:3mm 4mm 0}
      .codebox{margin:3mm 6mm 0;border:2px dashed #111;border-radius:3mm;text-align:center;padding:2mm}
      .codebox small{display:block;font-size:9pt;color:#444}
      .codebox b{display:block;font:bold 30pt monospace;letter-spacing:.2em;margin-left:.2em}
      .qr{text-align:center;margin-top:2mm} .qr svg{width:40mm;height:40mm}
      ol{list-style:none;margin:2mm 5mm 0;padding:0}
      li{display:flex;gap:3mm;align-items:flex-start;padding:2mm 0;border-top:1px solid #ddd}
      li i{flex:none;font-style:normal;font-weight:bold;width:6mm;height:6mm;line-height:6mm;border-radius:50%;background:#111;color:#fff;text-align:center;font-size:10pt}
      li p{margin:0;font-size:10.5pt;line-height:1.3}
      footer{margin:2mm 5mm 3mm;padding-top:2mm;border-top:1px solid #ddd;text-align:center;font-size:9.5pt;color:#333}
    </style></head><body>${slips.join('')}</body></html>`;
}
