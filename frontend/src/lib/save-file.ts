import { ApiError } from '@/api/client';

/** Saves a file the server sent (`parseAs: 'blob'`), under the name it gave, or `fallback`. */
export function saveFile(
  res: { response: Response; data?: unknown; error?: unknown },
  fallback: string,
): void {
  if (!res.response.ok || !(res.data instanceof Blob)) throw new ApiError(res.response.status, res.error);
  const name =
    /filename="([^"]+)"/.exec(res.response.headers.get('Content-Disposition') ?? '')?.[1] ?? fallback;
  const url = URL.createObjectURL(res.data);
  const link = Object.assign(document.createElement('a'), { href: url, download: name });
  document.body.append(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}
