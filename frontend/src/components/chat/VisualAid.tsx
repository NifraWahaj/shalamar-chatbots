/**
 * The picture or IMNCI video clip sent with a question (an .mp4 is a clip, with its captions in
 * the .vtt of the same name, if there is one). Hidden if it cannot be loaded: the question's
 * words stand on their own.
 */
export function VisualAid({ src, className }: { src: string; className?: string }) {
  if (src.toLowerCase().endsWith('.mp4')) {
    return (
      <video
        src={src}
        controls
        playsInline
        preload="metadata"
        aria-label="What to look for (video)"
        className={className}
        onError={(e) => {
          e.currentTarget.hidden = true;
        }}
      >
        <track kind="captions" src={src.replace(/\.mp4$/i, '.vtt')} srcLang="en" label="English" />
      </video>
    );
  }
  return (
    <img
      src={src}
      alt="What to look for"
      className={className}
      onError={(e) => {
        e.currentTarget.hidden = true;
      }}
    />
  );
}
