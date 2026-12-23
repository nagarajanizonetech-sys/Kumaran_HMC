import { useEffect, useState, type CSSProperties } from 'react';
import { fetchImageBlobUrl } from '../../utils/format';

interface AuthImageProps {
  doc?: { url?: string; dataUrl?: string; name?: string; mimeType?: string } | null;
  alt: string;
  className?: string;
  style?: CSSProperties;
}

export function AuthImage({ doc, alt, className, style }: AuthImageProps) {
  const [src, setSrc] = useState<string>(doc?.dataUrl || '');

  useEffect(() => {
    let active = true;
    if (!doc) {
      setSrc('');
      return;
    }
    if (doc.dataUrl) {
      setSrc(doc.dataUrl);
      return;
    }
    fetchImageBlobUrl(doc)
      .then((blobUrl) => {
        if (active) setSrc(blobUrl);
      })
      .catch(() => {
        if (active) setSrc('');
      });
    return () => {
      active = false;
    };
  }, [doc?.url, doc?.dataUrl]);

  if (!src) return null;
  return <img src={src} alt={alt} className={className} style={style} />;
}
