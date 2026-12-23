import { useCallback, useEffect, useRef, useState } from 'react';
import {
  Check,
  Crop as CropIcon,
  FlipHorizontal2,
  FlipVertical2,
  Redo2,
  RotateCcw,
  RotateCw,
  SlidersHorizontal,
  Sparkles,
  Undo2,
} from 'lucide-react';
import { Modal } from '../ui/Modal';
import { Button } from '../ui/Button';
import { Tabs } from '../ui/Tabs';
import { useToast } from '../ui/Toast';

export const MAX_LONG_EDGE = 2500;
export const JPEG_QUALITY = 0.85;
export const MAX_UPLOAD_BYTES = 25 * 1024 * 1024;
const PREVIEW_MAX_EDGE = 960;
const MAX_HISTORY = 25;

export interface CropRect {
  x: number; // 0..1
  y: number; // 0..1
  w: number; // 0..1
  h: number; // 0..1
}

export interface ImageEditState {
  rotate90: 0 | 90 | 180 | 270;
  flipH: boolean;
  flipV: boolean;
  straightenDeg: number; // -15..15 in 0.5 steps
  crop: CropRect | null;
  brightness: number; // -50..50
  contrast: number; // -50..50
  sharpness: number; // 0..100
  enhanceDoc: boolean;
}

export const DEFAULT_EDIT_STATE: ImageEditState = {
  rotate90: 0,
  flipH: false,
  flipV: false,
  straightenDeg: 0,
  crop: null,
  brightness: 0,
  contrast: 0,
  sharpness: 0,
  enhanceDoc: false,
};

type AspectPreset = 'Free' | 'Original' | 'A4' | 'A5' | '1:1' | '4:3';
const ASPECT_PRESETS: AspectPreset[] = ['Free', 'Original', 'A4', 'A5', '1:1', '4:3'];

export function isEditStateModified(s: ImageEditState): boolean {
  return (
    s.rotate90 !== 0 ||
    s.flipH ||
    s.flipV ||
    s.straightenDeg !== 0 ||
    (s.crop !== null && (s.crop.x > 0.001 || s.crop.y > 0.001 || s.crop.w < 0.999 || s.crop.h < 0.999)) ||
    s.brightness !== 0 ||
    s.contrast !== 0 ||
    s.sharpness !== 0 ||
    s.enhanceDoc
  );
}

export async function loadOrientedBitmap(blob: Blob): Promise<ImageBitmap> {
  try {
    return await createImageBitmap(blob, { imageOrientation: 'from-image' });
  } catch {
    return await createImageBitmap(blob);
  }
}

function rotatedBounds(srcW: number, srcH: number, totalDeg: number) {
  const rad = (totalDeg * Math.PI) / 180;
  const cos = Math.abs(Math.cos(rad));
  const sin = Math.abs(Math.sin(rad));
  return {
    rotW: Math.max(1, srcW * cos + srcH * sin),
    rotH: Math.max(1, srcW * sin + srcH * cos),
    rad,
  };
}

function applyAdjustmentsToCanvas(
  ctx: CanvasRenderingContext2D | OffscreenCanvasRenderingContext2D,
  width: number,
  height: number,
  state: ImageEditState,
) {
  const needsPixelPass =
    state.brightness !== 0 || state.contrast !== 0 || state.enhanceDoc || state.sharpness > 0;
  if (!needsPixelPass) return;

  const imgData = ctx.getImageData(0, 0, width, height);
  const d = imgData.data;

  const brightOffset = (state.brightness / 50) * 64;
  const effectiveContrast = state.enhanceDoc ? state.contrast + 22 : state.contrast;
  const cFactor = (259 * (effectiveContrast * 2 + 255)) / (255 * (259 - effectiveContrast * 2));

  if (state.brightness !== 0 || state.contrast !== 0 || state.enhanceDoc) {
    for (let i = 0; i < d.length; i += 4) {
      let r = d[i];
      let g = d[i + 1];
      let b = d[i + 2];

      if (state.enhanceDoc) {
        const gray = 0.299 * r + 0.587 * g + 0.114 * b;
        r = gray;
        g = gray;
        b = gray;
      }

      r = cFactor * (r + brightOffset - 128) + 128;
      g = cFactor * (g + brightOffset - 128) + 128;
      b = cFactor * (b + brightOffset - 128) + 128;

      d[i] = r < 0 ? 0 : r > 255 ? 255 : r;
      d[i + 1] = g < 0 ? 0 : g > 255 ? 255 : g;
      d[i + 2] = b < 0 ? 0 : b > 255 ? 255 : b;
    }
  }

  // Unsharp-mask 3x3 convolution for sharpness
  if (state.sharpness > 0 && width >= 3 && height >= 3) {
    const amount = (state.sharpness / 100) * 1.1;
    const src = new Uint8ClampedArray(d);
    const stride = width * 4;
    for (let y = 1; y < height - 1; y += 1) {
      for (let x = 1; x < width - 1; x += 1) {
        const idx = y * stride + x * 4;
        for (let ch = 0; ch < 3; ch += 1) {
          const center = src[idx + ch];
          const avg =
            (src[idx - stride + ch] +
              src[idx + stride + ch] +
              src[idx - 4 + ch] +
              src[idx + 4 + ch]) *
            0.25;
          const v = center + (center - avg) * amount;
          d[idx + ch] = v < 0 ? 0 : v > 255 ? 255 : v;
        }
      }
    }
  }

  ctx.putImageData(imgData, 0, 0);
}

export async function renderEditedPageBlob(
  bitmap: ImageBitmap,
  state: ImageEditState,
  maxLongEdge = MAX_LONG_EDGE,
): Promise<{ blob: Blob; width: number; height: number }> {
  const totalDeg = state.rotate90 + state.straightenDeg;
  const { rotW, rotH, rad } = rotatedBounds(bitmap.width, bitmap.height, totalDeg);

  const crop = state.crop ?? { x: 0, y: 0, w: 1, h: 1 };
  const cropW = Math.max(1, crop.w * rotW);
  const cropH = Math.max(1, crop.h * rotH);

  const scale = Math.min(1, maxLongEdge / Math.max(cropW, cropH));
  const outW = Math.max(1, Math.round(cropW * scale));
  const outH = Math.max(1, Math.round(cropH * scale));

  let canvas: HTMLCanvasElement | OffscreenCanvas;
  let ctx: CanvasRenderingContext2D | OffscreenCanvasRenderingContext2D | null;
  if (typeof OffscreenCanvas !== 'undefined') {
    canvas = new OffscreenCanvas(outW, outH);
    ctx = canvas.getContext('2d', { willReadFrequently: true });
  } else {
    const el = document.createElement('canvas');
    el.width = outW;
    el.height = outH;
    canvas = el;
    ctx = el.getContext('2d', { willReadFrequently: true });
  }
  if (!ctx) throw new Error('Could not initialize canvas context for image export.');

  ctx.fillStyle = '#FFFFFF';
  ctx.fillRect(0, 0, outW, outH);

  ctx.save();
  ctx.scale(scale, scale);
  ctx.translate(-crop.x * rotW, -crop.y * rotH);
  ctx.translate(rotW / 2, rotH / 2);
  ctx.rotate(rad);
  ctx.scale(state.flipH ? -1 : 1, state.flipV ? -1 : 1);
  ctx.drawImage(bitmap, -bitmap.width / 2, -bitmap.height / 2);
  ctx.restore();

  applyAdjustmentsToCanvas(ctx, outW, outH, state);

  let blob: Blob;
  if ('convertToBlob' in canvas) {
    blob = await canvas.convertToBlob({ type: 'image/jpeg', quality: JPEG_QUALITY });
  } else {
    blob = await new Promise<Blob>((resolve, reject) => {
      (canvas as HTMLCanvasElement).toBlob(
        (b) => (b ? resolve(b) : reject(new Error('Failed to encode JPEG.'))),
        'image/jpeg',
        JPEG_QUALITY,
      );
    });
  }

  // Release canvas memory
  canvas.width = 0;
  canvas.height = 0;

  return { blob, width: outW, height: outH };
}

type DragHandle = 'move' | 'nw' | 'n' | 'ne' | 'e' | 'se' | 's' | 'sw' | 'w';

interface PageImageEditorProps {
  open: boolean;
  pageNumber: number;
  originalBlob: Blob;
  initialState?: ImageEditState;
  maxUploadBytes?: number;
  onCancel: () => void;
  onApply: (result: { blob: Blob; width: number; height: number; editState: ImageEditState; edited: boolean }) => void;
}

export function PageImageEditor({
  open,
  pageNumber,
  originalBlob,
  initialState,
  maxUploadBytes = MAX_UPLOAD_BYTES,
  onCancel,
  onApply,
}: PageImageEditorProps) {
  const maxUploadMb = Math.max(1, Math.round(maxUploadBytes / (1024 * 1024)));
  const toast = useToast();
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const previewBitmapRef = useRef<ImageBitmap | null>(null);
  const origDimsRef = useRef<{ w: number; h: number }>({ w: 1, h: 1 });
  const rafRef = useRef<number | null>(null);

  const [tab, setTab] = useState<'crop' | 'adjust'>('crop');
  const [history, setHistory] = useState<ImageEditState[]>([initialState ?? DEFAULT_EDIT_STATE]);
  const [historyIdx, setHistoryIdx] = useState(0);
  const [draft, setDraft] = useState<ImageEditState>(initialState ?? DEFAULT_EDIT_STATE);
  const [cropBox, setCropBox] = useState<CropRect>(initialState?.crop ?? { x: 0, y: 0, w: 1, h: 1 });
  const [aspectPreset, setAspectPreset] = useState<AspectPreset>('Free');
  const [showGrid, setShowGrid] = useState(false);
  const [loadingBitmap, setLoadingBitmap] = useState(true);
  const [applying, setApplying] = useState(false);

  const dragStateRef = useRef<{
    handle: DragHandle;
    startX: number;
    startY: number;
    startBox: CropRect;
    rectW: number;
    rectH: number;
  } | null>(null);

  const commitState = useCallback(
    (next: ImageEditState) => {
      setDraft(next);
      setHistory((prev) => {
        const sliced = prev.slice(0, historyIdx + 1);
        const updated = [...sliced, next].slice(-MAX_HISTORY);
        setHistoryIdx(updated.length - 1);
        return updated;
      });
    },
    [historyIdx],
  );

  // Load downscaled preview bitmap on open; release on close/unmount
  useEffect(() => {
    if (!open) return;
    let active = true;
    const init = initialState ?? DEFAULT_EDIT_STATE;
    setHistory([init]);
    setHistoryIdx(0);
    setDraft(init);
    setCropBox(init.crop ?? { x: 0, y: 0, w: 1, h: 1 });
    setTab('crop');
    setLoadingBitmap(true);

    (async () => {
      try {
        const fullBmp = await loadOrientedBitmap(originalBlob);
        if (!active) {
          fullBmp.close();
          return;
        }
        origDimsRef.current = { w: fullBmp.width, h: fullBmp.height };
        const scale = Math.min(1, PREVIEW_MAX_EDGE / Math.max(fullBmp.width, fullBmp.height));
        const pw = Math.max(1, Math.round(fullBmp.width * scale));
        const ph = Math.max(1, Math.round(fullBmp.height * scale));
        const prevBmp =
          scale < 1
            ? await createImageBitmap(fullBmp, { resizeWidth: pw, resizeHeight: ph, resizeQuality: 'high' })
            : fullBmp;
        if (prevBmp !== fullBmp) fullBmp.close();
        if (!active) {
          prevBmp.close();
          return;
        }
        previewBitmapRef.current?.close();
        previewBitmapRef.current = prevBmp;
        setLoadingBitmap(false);
      } catch {
        if (active) {
          setLoadingBitmap(false);
          toast.push('Could not load image for editing.', 'error');
        }
      }
    })();

    return () => {
      active = false;
      if (rafRef.current !== null) cancelAnimationFrame(rafRef.current);
      previewBitmapRef.current?.close();
      previewBitmapRef.current = null;
      if (canvasRef.current) {
        canvasRef.current.width = 0;
        canvasRef.current.height = 0;
      }
    };
  }, [open, originalBlob, initialState, toast]);

  // Render preview canvas with rAF throttling
  useEffect(() => {
    if (!open || loadingBitmap) return;
    const bmp = previewBitmapRef.current;
    const canvas = canvasRef.current;
    if (!bmp || !canvas) return;

    if (rafRef.current !== null) cancelAnimationFrame(rafRef.current);
    rafRef.current = requestAnimationFrame(() => {
      rafRef.current = null;
      const totalDeg = draft.rotate90 + draft.straightenDeg;
      const { rotW, rotH, rad } = rotatedBounds(bmp.width, bmp.height, totalDeg);

      // In Crop tab, show full rotated frame so user can drag crop box; in Adjust tab, show cropped view
      const activeCrop = tab === 'crop' ? { x: 0, y: 0, w: 1, h: 1 } : draft.crop ?? { x: 0, y: 0, w: 1, h: 1 };
      const outW = Math.max(1, Math.round(activeCrop.w * rotW));
      const outH = Math.max(1, Math.round(activeCrop.h * rotH));

      canvas.width = outW;
      canvas.height = outH;
      const ctx = canvas.getContext('2d', { willReadFrequently: true });
      if (!ctx) return;

      ctx.fillStyle = '#FFFFFF';
      ctx.fillRect(0, 0, outW, outH);
      ctx.save();
      ctx.translate(-activeCrop.x * rotW, -activeCrop.y * rotH);
      ctx.translate(rotW / 2, rotH / 2);
      ctx.rotate(rad);
      ctx.scale(draft.flipH ? -1 : 1, draft.flipV ? -1 : 1);
      ctx.drawImage(bmp, -bmp.width / 2, -bmp.height / 2);
      ctx.restore();

      applyAdjustmentsToCanvas(ctx, outW, outH, draft);
    });
  }, [open, loadingBitmap, draft, tab]);

  const handleUndo = useCallback(() => {
    if (historyIdx <= 0) return;
    const nextIdx = historyIdx - 1;
    const target = history[nextIdx];
    setHistoryIdx(nextIdx);
    setDraft(target);
    setCropBox(target.crop ?? { x: 0, y: 0, w: 1, h: 1 });
  }, [history, historyIdx]);

  const handleRedo = useCallback(() => {
    if (historyIdx >= history.length - 1) return;
    const nextIdx = historyIdx + 1;
    const target = history[nextIdx];
    setHistoryIdx(nextIdx);
    setDraft(target);
    setCropBox(target.crop ?? { x: 0, y: 0, w: 1, h: 1 });
  }, [history, historyIdx]);

  const handleResetAll = () => {
    setAspectPreset('Free');
    setCropBox({ x: 0, y: 0, w: 1, h: 1 });
    commitState(DEFAULT_EDIT_STATE);
  };

  const applyCropPreset = (preset: AspectPreset) => {
    setAspectPreset(preset);
    if (preset === 'Free') return;
    const { w: ow, h: oh } = origDimsRef.current;
    const totalDeg = draft.rotate90 + draft.straightenDeg;
    const { rotW, rotH } = rotatedBounds(ow, oh, totalDeg);

    let targetRatio = rotW / rotH;
    if (preset === 'Original') targetRatio = ow / oh;
    else if (preset === 'A4' || preset === 'A5') targetRatio = 1 / Math.SQRT2;
    else if (preset === '1:1') targetRatio = 1;
    else if (preset === '4:3') targetRatio = 4 / 3;

    // Fit largest centered box with targetRatio inside normalized rotated frame
    const frameRatio = rotW / rotH;
    let nw = 1;
    let nh = 1;
    if (targetRatio > frameRatio) {
      nw = 0.9;
      nh = (0.9 * frameRatio) / targetRatio;
    } else {
      nh = 0.9;
      nw = (0.9 * targetRatio) / frameRatio;
    }
    const nextBox = { x: (1 - nw) / 2, y: (1 - nh) / 2, w: nw, h: nh };
    setCropBox(nextBox);
    commitState({ ...draft, crop: nextBox });
  };

  const onCropPointerDown = (handle: DragHandle, e: React.PointerEvent) => {
    e.preventDefault();
    e.stopPropagation();
    const canvas = canvasRef.current;
    if (!canvas) return;
    const rect = canvas.getBoundingClientRect();
    (e.currentTarget as HTMLElement).setPointerCapture(e.pointerId);
    setShowGrid(true);
    dragStateRef.current = {
      handle,
      startX: e.clientX,
      startY: e.clientY,
      startBox: { ...cropBox },
      rectW: Math.max(1, rect.width),
      rectH: Math.max(1, rect.height),
    };
  };

  const onCropPointerMove = (e: React.PointerEvent) => {
    const ds = dragStateRef.current;
    if (!ds) return;
    const dx = (e.clientX - ds.startX) / ds.rectW;
    const dy = (e.clientY - ds.startY) / ds.rectH;
    const minSize = 0.08;
    let { x, y, w, h } = ds.startBox;

    if (ds.handle === 'move') {
      x = Math.max(0, Math.min(1 - w, x + dx));
      y = Math.max(0, Math.min(1 - h, y + dy));
    } else {
      if (ds.handle.includes('w')) {
        const nx = Math.max(0, Math.min(x + w - minSize, x + dx));
        w = w + (x - nx);
        x = nx;
      }
      if (ds.handle.includes('e')) {
        w = Math.max(minSize, Math.min(1 - x, w + dx));
      }
      if (ds.handle.includes('n')) {
        const ny = Math.max(0, Math.min(y + h - minSize, y + dy));
        h = h + (y - ny);
        y = ny;
      }
      if (ds.handle.includes('s')) {
        h = Math.max(minSize, Math.min(1 - y, h + dy));
      }
    }
    setCropBox({ x, y, w, h });
  };

  const onCropPointerUp = () => {
    if (!dragStateRef.current) return;
    dragStateRef.current = null;
    setShowGrid(false);
    const isFull = cropBox.x <= 0.002 && cropBox.y <= 0.002 && cropBox.w >= 0.996 && cropBox.h >= 0.996;
    commitState({ ...draft, crop: isFull ? null : cropBox });
  };

  const onCropKeyDown = (e: React.KeyboardEvent) => {
    const step = e.shiftKey ? 0.05 : 0.015;
    if (e.key === 'ArrowLeft') {
      e.preventDefault();
      const next = { ...cropBox, x: Math.max(0, cropBox.x - step) };
      setCropBox(next);
      commitState({ ...draft, crop: next });
    } else if (e.key === 'ArrowRight') {
      e.preventDefault();
      const next = { ...cropBox, x: Math.min(1 - cropBox.w, cropBox.x + step) };
      setCropBox(next);
      commitState({ ...draft, crop: next });
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      const next = { ...cropBox, y: Math.max(0, cropBox.y - step) };
      setCropBox(next);
      commitState({ ...draft, crop: next });
    } else if (e.key === 'ArrowDown') {
      e.preventDefault();
      const next = { ...cropBox, y: Math.min(1 - cropBox.h, cropBox.y + step) };
      setCropBox(next);
      commitState({ ...draft, crop: next });
    } else if (e.key === 'Enter') {
      e.preventDefault();
      const isFull = cropBox.x <= 0.002 && cropBox.y <= 0.002 && cropBox.w >= 0.996 && cropBox.h >= 0.996;
      commitState({ ...draft, crop: isFull ? null : cropBox });
      setTab('adjust');
    }
  };

  const handleApply = async () => {
    if (applying) return;
    setApplying(true);
    let fullBmp: ImageBitmap | null = null;
    try {
      const finalState: ImageEditState = {
        ...draft,
        crop:
          cropBox.x <= 0.002 && cropBox.y <= 0.002 && cropBox.w >= 0.996 && cropBox.h >= 0.996
            ? null
            : cropBox,
      };
      fullBmp = await loadOrientedBitmap(originalBlob);
      const { blob, width, height } = await renderEditedPageBlob(fullBmp, finalState, MAX_LONG_EDGE);
      if (blob.size > maxUploadBytes) {
        toast.push(`Edited image exceeds the ${maxUploadMb} MB limit. Try cropping or reducing sharpness.`, 'error');
        setApplying(false);
        return;
      }
      onApply({
        blob,
        width,
        height,
        editState: finalState,
        edited: isEditStateModified(finalState),
      });
    } catch (err) {
      toast.push(err instanceof Error ? err.message : 'Failed to apply image edits.', 'error');
    } finally {
      fullBmp?.close();
      setApplying(false);
    }
  };

  const handles: { id: DragHandle; style: React.CSSProperties; label: string }[] = [
    { id: 'nw', style: { top: -8, left: -8, cursor: 'nwse-resize' }, label: 'Top-left crop handle' },
    { id: 'n', style: { top: -8, left: '50%', transform: 'translateX(-50%)', cursor: 'ns-resize' }, label: 'Top crop handle' },
    { id: 'ne', style: { top: -8, right: -8, cursor: 'nesw-resize' }, label: 'Top-right crop handle' },
    { id: 'e', style: { top: '50%', right: -8, transform: 'translateY(-50%)', cursor: 'ew-resize' }, label: 'Right crop handle' },
    { id: 'se', style: { bottom: -8, right: -8, cursor: 'nwse-resize' }, label: 'Bottom-right crop handle' },
    { id: 's', style: { bottom: -8, left: '50%', transform: 'translateX(-50%)', cursor: 'ns-resize' }, label: 'Bottom crop handle' },
    { id: 'sw', style: { bottom: -8, left: -8, cursor: 'nesw-resize' }, label: 'Bottom-left crop handle' },
    { id: 'w', style: { top: '50%', left: -8, transform: 'translateY(-50%)', cursor: 'ew-resize' }, label: 'Left crop handle' },
  ];

  return (
    <Modal
      open={open}
      onClose={onCancel}
      title={`Edit Page ${pageNumber}`}
      subtitle="Rotate, straighten, crop, and adjust document clarity before uploading."
      wide
      footer={
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', width: '100%', flexWrap: 'wrap', gap: 8 }}>
          <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
            <Button type="button" variant="ghost" size="small" disabled={historyIdx <= 0 || applying} onClick={handleUndo} icon={<Undo2 size={14} />}>
              Undo
            </Button>
            <Button type="button" variant="ghost" size="small" disabled={historyIdx >= history.length - 1 || applying} onClick={handleRedo} icon={<Redo2 size={14} />}>
              Redo
            </Button>
            <Button type="button" variant="ghost" size="small" disabled={applying} onClick={handleResetAll} icon={<RotateCcw size={14} />}>
              Reset to original
            </Button>
          </div>
          <div style={{ display: 'flex', gap: 8 }}>
            <Button type="button" variant="ghost" onClick={onCancel} disabled={applying}>
              Cancel
            </Button>
            <Button type="button" variant="primary" onClick={handleApply} disabled={loadingBitmap || applying} icon={<Check size={14} />}>
              {applying ? 'Applying...' : 'Apply'}
            </Button>
          </div>
        </div>
      }
    >
      <div className="stack" style={{ maxWidth: '100%', overflowX: 'hidden' }}>
        {/* Large Canvas Preview */}
        <div
          style={{
            position: 'relative',
            background: '#0B171B',
            borderRadius: 10,
            minHeight: 260,
            maxHeight: '52vh',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            padding: 12,
            overflow: 'hidden',
            userSelect: 'none',
          }}
        >
          {loadingBitmap ? (
            <span style={{ color: '#CBD5E1', fontSize: 13 }}>Preparing image editor...</span>
          ) : (
            <div style={{ position: 'relative', display: 'inline-block', lineHeight: 0 }}>
              <canvas
                ref={canvasRef}
                style={{
                  maxWidth: '100%',
                  maxHeight: '48vh',
                  width: 'auto',
                  height: 'auto',
                  display: 'block',
                  borderRadius: 4,
                }}
              />

              {/* Faint 3x3 Grid Overlay while Straightening / Cropping */}
              {(showGrid || tab === 'crop') && (
                <div
                  aria-hidden="true"
                  style={{
                    position: 'absolute',
                    inset: 0,
                    pointerEvents: 'none',
                    opacity: showGrid ? 0.55 : 0.18,
                    backgroundImage:
                      'linear-gradient(to right, rgba(255,255,255,0.45) 1px, transparent 1px), linear-gradient(to bottom, rgba(255,255,255,0.45) 1px, transparent 1px)',
                    backgroundSize: '33.333% 33.333%',
                  }}
                />
              )}

              {/* Draggable/Resizable Crop Box Overlay */}
              {tab === 'crop' && (
                <div
                  role="region"
                  aria-label="Crop box (use arrow keys to nudge, Enter to apply)"
                  tabIndex={0}
                  onKeyDown={onCropKeyDown}
                  onPointerMove={onCropPointerMove}
                  onPointerUp={onCropPointerUp}
                  onPointerCancel={onCropPointerUp}
                  onPointerDown={(e) => onCropPointerDown('move', e)}
                  style={{
                    position: 'absolute',
                    left: `${cropBox.x * 100}%`,
                    top: `${cropBox.y * 100}%`,
                    width: `${cropBox.w * 100}%`,
                    height: `${cropBox.h * 100}%`,
                    border: '2px solid #2DD4BF',
                    boxShadow: '0 0 0 9999px rgba(11, 23, 27, 0.58)',
                    cursor: 'move',
                    touchAction: 'none',
                    boxSizing: 'border-box',
                  }}
                >
                  {handles.map((h) => (
                    <div
                      key={h.id}
                      role="slider"
                      aria-label={h.label}
                      aria-valuenow={Math.round(cropBox.w * 100)}
                      onPointerDown={(e) => onCropPointerDown(h.id, e)}
                      style={{
                        position: 'absolute',
                        width: 16,
                        height: 16,
                        borderRadius: '50%',
                        background: '#FFFFFF',
                        border: '2px solid #0F766E',
                        touchAction: 'none',
                        ...h.style,
                      }}
                    />
                  ))}
                </div>
              )}
            </div>
          )}
        </div>

        {/* Bottom Toolbar (Mobile-friendly, pinch-free, no horizontal overflow at 360px) */}
        <Tabs
          idPrefix="page-editor"
          ariaLabel="Image editor tools"
          items={[
            { id: 'crop', label: 'Crop & Rotate' },
            { id: 'adjust', label: 'Adjust' },
          ]}
          selected={tab}
          onChange={(next) => setTab(next as 'crop' | 'adjust')}
        />

        {tab === 'crop' ? (
          <div className="stack" style={{ gap: 10 }}>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, alignItems: 'center' }}>
              <Button
                type="button"
                variant="secondary"
                size="small"
                onClick={() => commitState({ ...draft, rotate90: ((draft.rotate90 + 270) % 360) as ImageEditState['rotate90'] })}
                icon={<RotateCcw size={13} />}
              >
                Rotate 90° L
              </Button>
              <Button
                type="button"
                variant="secondary"
                size="small"
                onClick={() => commitState({ ...draft, rotate90: ((draft.rotate90 + 90) % 360) as ImageEditState['rotate90'] })}
                icon={<RotateCw size={13} />}
              >
                Rotate 90° R
              </Button>
              <Button
                type="button"
                variant="secondary"
                size="small"
                onClick={() => commitState({ ...draft, flipH: !draft.flipH })}
                icon={<FlipHorizontal2 size={13} />}
              >
                Flip H
              </Button>
              <Button
                type="button"
                variant="secondary"
                size="small"
                onClick={() => commitState({ ...draft, flipV: !draft.flipV })}
                icon={<FlipVertical2 size={13} />}
              >
                Flip V
              </Button>
            </div>

            <div className="field">
              <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 12 }}>
                <label htmlFor="editor-straighten">Straighten ({draft.straightenDeg.toFixed(1)}°)</label>
                {draft.straightenDeg !== 0 && (
                  <button
                    type="button"
                    className="btn btn-ghost btn-small"
                    onClick={() => commitState({ ...draft, straightenDeg: 0 })}
                  >
                    Zero
                  </button>
                )}
              </div>
              <input
                id="editor-straighten"
                type="range"
                min={-15}
                max={15}
                step={0.5}
                value={draft.straightenDeg}
                onPointerDown={() => setShowGrid(true)}
                onPointerUp={() => {
                  setShowGrid(false);
                  commitState(draft);
                }}
                onChange={(e) => setDraft({ ...draft, straightenDeg: Number(e.target.value) })}
                style={{ width: '100%' }}
              />
            </div>

            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, alignItems: 'center' }}>
              <span style={{ fontSize: 12, color: 'var(--muted)', display: 'inline-flex', alignItems: 'center', gap: 4 }}>
                <CropIcon size={13} /> Aspect:
              </span>
              {ASPECT_PRESETS.map((preset) => (
                <Button
                  key={preset}
                  type="button"
                  size="small"
                  variant={aspectPreset === preset ? 'primary' : 'ghost'}
                  onClick={() => applyCropPreset(preset)}
                >
                  {preset}
                </Button>
              ))}
            </div>
          </div>
        ) : (
          <div className="stack" style={{ gap: 10 }}>
            <div className="form-grid three" style={{ gap: 10 }}>
              <div className="field">
                <label htmlFor="editor-brightness">Brightness ({draft.brightness > 0 ? `+${draft.brightness}` : draft.brightness})</label>
                <input
                  id="editor-brightness"
                  type="range"
                  min={-50}
                  max={50}
                  step={1}
                  value={draft.brightness}
                  onPointerUp={() => commitState(draft)}
                  onChange={(e) => setDraft({ ...draft, brightness: Number(e.target.value) })}
                  style={{ width: '100%' }}
                />
              </div>
              <div className="field">
                <label htmlFor="editor-contrast">Contrast ({draft.contrast > 0 ? `+${draft.contrast}` : draft.contrast})</label>
                <input
                  id="editor-contrast"
                  type="range"
                  min={-50}
                  max={50}
                  step={1}
                  value={draft.contrast}
                  onPointerUp={() => commitState(draft)}
                  onChange={(e) => setDraft({ ...draft, contrast: Number(e.target.value) })}
                  style={{ width: '100%' }}
                />
              </div>
              <div className="field">
                <label htmlFor="editor-sharpness">Sharpness ({draft.sharpness})</label>
                <input
                  id="editor-sharpness"
                  type="range"
                  min={0}
                  max={100}
                  step={5}
                  value={draft.sharpness}
                  onPointerUp={() => commitState(draft)}
                  onChange={(e) => setDraft({ ...draft, sharpness: Number(e.target.value) })}
                  style={{ width: '100%' }}
                />
              </div>
            </div>

            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8 }}>
              <label style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontSize: 12.5, cursor: 'pointer' }}>
                <input
                  type="checkbox"
                  checked={draft.enhanceDoc}
                  onChange={(e) => commitState({ ...draft, enhanceDoc: e.target.checked })}
                />
                <Sparkles size={14} /> Black &amp; white / Enhance document
              </label>
              <Button
                type="button"
                variant="ghost"
                size="small"
                onClick={() => commitState({ ...draft, brightness: 0, contrast: 0, sharpness: 0, enhanceDoc: false })}
                icon={<SlidersHorizontal size={13} />}
              >
                Reset adjustments
              </Button>
            </div>

            <p style={{ margin: 0, fontSize: 11.5, color: '#92400E', background: '#FEF3C7', padding: '6px 10px', borderRadius: 6 }}>
              Note: Do not use &ldquo;Black &amp; white / Enhance document&rdquo; for X-ray or CT images — it discards subtle grayscale diagnostic detail.
            </p>
          </div>
        )}
      </div>
    </Modal>
  );
}
