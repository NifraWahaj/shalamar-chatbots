/** One person's code, shown once, with what the slip says about its chatbot. */
export type IssuedCode = {
  phone: string;
  relation: string;
  /** Who the code is for; blank for a chatbot that registers only the number. */
  name: string;
  code: string;
  qr_url: string;
  /** The chatbot's name, and its line on the slip: English, then each other language (blank where not agreed). */
  chatbot: string;
  slip_line: string[];
};
export type IssuedCodes = { title: string; codes: IssuedCode[]; hours: number; warnings: string[] };

/** What the server gave for a chatbot's person, for the popup and the slip. */
export const issuedCode = (
  form: { name: string; slip_line: string[] },
  out: { phone: string; code: string; qr_url: string },
  name: string,
  relation = '',
): IssuedCode => ({
  phone: out.phone,
  relation,
  name: name.trim(),
  code: out.code,
  qr_url: out.qr_url,
  chatbot: form.name,
  slip_line: form.slip_line,
});
