import { useCallback, useContext, useEffect, useRef, useState } from 'react';
import { PDFDocument } from 'pdf-lib';
import {
  AlertTriangle,
  ArrowLeft,
  ArrowRight,
  Camera,
  Check,
  Edit2,
  FilePlus2,
  FlipHorizontal2,
  RefreshCw,
  RotateCcw,
  Sparkles,
  Trash2,
  UploadCloud,
} from 'lucide-react';
import { Modal } from '../ui/Modal';
import { Button } from '../ui/Button';
import { Badge } from '../ui/Badge';
import { useToast } from '../ui/Toast';
import { ApiDataContext } from '../../services/api/ApiProvider';
import {
  loadOrientedBitmap,
  PageImageEditor,
  renderEditedPageBlob,
  DEFAULT_EDIT_STATE,
  type ImageEditState,
} from './PageImageEditor';

const DEVICE_STORAGE_KEY = 'orthonova_capture_device_id';
const MAX_UPLOAD_BYTES = 25 * 1024 * 1024;
const MAX_LONG_EDGE = 2500;
const JPEG_QUALITY = 0.85;

interface CapturedPage {
  id: string;
  originalBlob: Blob;
  blob: Blob;
  previewUrl: string;
  width: number;
  height: number;
  mimeType: string;
  name?: string;
  edited: boolean;
  editState?: ImageEditState;
}

function isEditableImageMime(mimeType: string, name?: string): boolean {
  const lower = (mimeType || '').toLowerCase();
  const ext = (name || '').toLowerCase();
  if (lower === 'application/pdf' || ext.endsWith('.pdf')) return false;
  if (lower === 'image/tiff' || ext.endsWith('.tif') || ext.endsWith('.tiff')) return false;
  return lower.startsWith('image/') || /\.(jpe?g|png|webp)$/i.test(ext);
}

export interface CaptureDocumentModalProps {
  open: boolean;
  onClose: () => void;
  defaultCategory?: string;
  defaultFileName?: string;
  categories?: string[];
  maxUploadBytes?: number;
  onUploadFiles: (files: File[], category: string) => Promise<void>;
  onFallbackUpload?: () => void;
}

function defaultFileBaseName(category: string): string {
  const now = new Date();
  const pad = (n: number) => String(n).padStart(2, '0');
  const stamp = `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())} ${pad(now.getHours())}-${pad(now.getMinutes())}`;
  return `${category || 'Document'} ${stamp}`;
}

function formatFriendlyError(err: unknown): string {
  if (typeof window !== 'undefined' && !window.isSecureContext) {
    return 'Camera access requires a secure context (HTTPS or localhost). Use normal file upload instead.';
  }
  const name = err instanceof DOMException ? err.name : (err as { name?: string })?.name || '';
  if (name === 'NotAllowedError' || name === 'PermissionDeniedError') {
    return 'Camera permission was denied. In Chrome or Edge, click the camera/lock icon in the address bar, set Camera to Allow, then click Retry — or use normal file upload.';
  }
  if (name === 'NotFoundError' || name === 'DevicesNotFoundError' || name === 'OverconstrainedError') {
    return 'No compatible camera was found. Connect a webcam or USB camera and click Refresh, or use normal file upload.';
  }
  if (name === 'NotReadableError' || name === 'TrackStartError') {
    return 'Camera is currently in use by another app. Close the other app and click Retry, or use normal file upload.';
  }
  return err instanceof Error ? err.message : 'Unable to start camera. Use normal file upload instead.';
}

function applyContrastGrayscale(ctx: CanvasRenderingContext2D, width: number, height: number) {
  const imgData = ctx.getImageData(0, 0, width, height);
  const d = imgData.data;
  const contrast = 1.35;
  const intercept = 128 * (1 - contrast);
  for (let i = 0; i < d.length; i += 4) {
    const gray = 0.299 * d[i] + 0.587 * d[i + 1] + 0.114 * d[i + 2];
    const v = Math.max(0, Math.min(255, gray * contrast + intercept));
    d[i] = v;
    d[i + 1] = v;
    d[i + 2] = v;
  }
  ctx.putImageData(imgData, 0, 0);
}

export function CaptureDocumentModal({
  open,
  onClose,
  defaultCategory = 'Other',
  defaultFileName,
  categories,
  maxUploadBytes: propMaxUploadBytes,
  onUploadFiles,
  onFallbackUpload,
}: CaptureDocumentModalProps) {
  const apiCtx = useContext(ApiDataContext);
  const effectiveMaxBytes = propMaxUploadBytes ?? apiCtx?.state.uploadLimits?.maxUploadBytes ?? MAX_UPLOAD_BYTES;
  const effectiveMaxMb = Math.max(1, Math.round(effectiveMaxBytes / (1024 * 1024)));
  const toast = useToast();
  const videoRef = useRef<HTMLVideoElement>(null);
  const importInputRef = useRef<HTMLInputElement>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const pagesRef = useRef<CapturedPage[]>([]);
  const stagedRef = useRef<CapturedPage | null>(null);

  const [category, setCategory] = useState(defaultCategory);
  const [devices, setDevices] = useState<MediaDeviceInfo[]>([]);
  const [selectedDeviceId, setSelectedDeviceId] = useState<string>(() => {
    try {
      return window.localStorage.getItem(DEVICE_STORAGE_KEY) || '';
    } catch {
      return '';
    }
  });
  const [facingMode, setFacingMode] = useState<'environment' | 'user'>('environment');
  const [cameraError, setCameraError] = useState<string | null>(null);
  const [starting, setStarting] = useState(false);
  const [videoReady, setVideoReady] = useState(false);

  const [stagedPage, setStagedPage] = useState<CapturedPage | null>(null);
  const [pages, setPages] = useState<CapturedPage[]>([]);
  const [retakeIndex, setRetakeIndex] = useState<number | null>(null);
  const [editingIndex, setEditingIndex] = useState<number | null>(null);
  const [enhanceScan, setEnhanceScan] = useState(false);
  const [outputMode, setOutputMode] = useState<'pdf' | 'images'>('images');
  const [fileNameBase, setFileNameBase] = useState(() => defaultFileName || defaultFileBaseName(defaultCategory));
  const [fileNameEdited, setFileNameEdited] = useState(false);

  useEffect(() => {
    if (open) {
      setCategory(defaultCategory);
      setFileNameBase(defaultFileName || defaultFileBaseName(defaultCategory));
      setFileNameEdited(Boolean(defaultFileName));
    }
  }, [open, defaultCategory, defaultFileName]);
  const [uploading, setUploading] = useState(false);

  pagesRef.current = pages;
  stagedRef.current = stagedPage;

  useEffect(() => {
    setCategory(defaultCategory);
    if (!fileNameEdited) {
      setFileNameBase(defaultFileBaseName(defaultCategory));
    }
  }, [defaultCategory, open]);

  useEffect(() => {
    if (pages.length > 1) {
      setOutputMode('pdf');
    }
  }, [pages.length]);

  const stopStream = useCallback(() => {
    setVideoReady(false);
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((t) => {
        t.onended = null;
        t.stop();
      });
      streamRef.current = null;
    }
    if (videoRef.current) {
      videoRef.current.srcObject = null;
    }
  }, []);

  const cleanupAllFrames = useCallback(() => {
    if (stagedRef.current) {
      URL.revokeObjectURL(stagedRef.current.previewUrl);
      stagedRef.current = null;
    }
    for (const p of pagesRef.current) {
      URL.revokeObjectURL(p.previewUrl);
    }
    setStagedPage(null);
    setPages([]);
    setRetakeIndex(null);
    setEditingIndex(null);
    setOutputMode('images');
    setFileNameEdited(false);
  }, []);

  const refreshDevices = useCallback(async () => {
    if (!navigator.mediaDevices?.enumerateDevices) return;
    try {
      const all = await navigator.mediaDevices.enumerateDevices();
      const videoInputs = all.filter((d) => d.kind === 'videoinput');
      setDevices(videoInputs);
      if (selectedDeviceId && !videoInputs.some((d) => d.deviceId === selectedDeviceId)) {
        setSelectedDeviceId(videoInputs[0]?.deviceId || '');
      }
    } catch {
      // ignore enumeration errors
    }
  }, [selectedDeviceId]);

  const startCamera = useCallback(async () => {
    stopStream();
    setCameraError(null);
    if (typeof window !== 'undefined' && !window.isSecureContext) {
      setCameraError(formatFriendlyError(new Error('Insecure context')));
      return;
    }
    if (!navigator.mediaDevices?.getUserMedia) {
      setCameraError('Camera API is not supported in this browser. Use normal file upload instead.');
      return;
    }

    setStarting(true);
    try {
      const videoConstraints: MediaTrackConstraints = selectedDeviceId
        ? {
            deviceId: { exact: selectedDeviceId },
            width: { ideal: 1920 },
            height: { ideal: 1080 },
          }
        : {
            facingMode: { ideal: facingMode },
            width: { ideal: 1920 },
            height: { ideal: 1080 },
          };

      let stream: MediaStream;
      try {
        stream = await navigator.mediaDevices.getUserMedia({ video: videoConstraints, audio: false });
      } catch (firstErr) {
        if (selectedDeviceId) {
          stream = await navigator.mediaDevices.getUserMedia({
            video: { facingMode: { ideal: facingMode }, width: { ideal: 1920 }, height: { ideal: 1080 } },
            audio: false,
          });
        } else {
          throw firstErr;
        }
      }

      streamRef.current = stream;
      const track = stream.getVideoTracks()[0];
      if (track) {
        track.onended = () => {
          setCameraError('Camera was disconnected or stopped. Reconnect the device and click Retry, or use file upload.');
        };
      }
      if (videoRef.current) {
        videoRef.current.srcObject = stream;
        await videoRef.current.play().catch(() => {});
        if (videoRef.current.videoWidth > 0) setVideoReady(true);
      }
      await refreshDevices();
    } catch (err) {
      setCameraError(formatFriendlyError(err));
    } finally {
      setStarting(false);
    }
  }, [facingMode, refreshDevices, selectedDeviceId, stopStream]);

  useEffect(() => {
    if (!open) {
      stopStream();
      cleanupAllFrames();
      return;
    }
    startCamera();
    const onDeviceChange = () => {
      refreshDevices();
    };
    navigator.mediaDevices?.addEventListener?.('devicechange', onDeviceChange);
    return () => {
      navigator.mediaDevices?.removeEventListener?.('devicechange', onDeviceChange);
      stopStream();
      cleanupAllFrames();
    };
  }, [open, startCamera, stopStream, cleanupAllFrames, refreshDevices]);

  const handleDeviceChange = (deviceId: string) => {
    setSelectedDeviceId(deviceId);
    try {
      if (deviceId) window.localStorage.setItem(DEVICE_STORAGE_KEY, deviceId);
      else window.localStorage.removeItem(DEVICE_STORAGE_KEY);
    } catch {
      // ignore
    }
  };

  const captureFrame = () => {
    const video = videoRef.current;
    if (!video || !video.videoWidth) {
      toast.push('Camera preview is not ready yet.', 'error');
      return;
    }
    const srcW = video.videoWidth;
    const srcH = video.videoHeight;
    const scale = Math.min(1, MAX_LONG_EDGE / Math.max(srcW, srcH));
    const dstW = Math.max(1, Math.round(srcW * scale));
    const dstH = Math.max(1, Math.round(srcH * scale));

    const canvas = document.createElement('canvas');
    canvas.width = dstW;
    canvas.height = dstH;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    ctx.drawImage(video, 0, 0, dstW, dstH);
    if (enhanceScan) {
      applyContrastGrayscale(ctx, dstW, dstH);
    }

    canvas.toBlob(
      (blob) => {
        if (!blob) {
          toast.push('Could not capture frame.', 'error');
          return;
        }
        const previewUrl = URL.createObjectURL(blob);
        if (stagedPage) URL.revokeObjectURL(stagedPage.previewUrl);
        setStagedPage({
          id: `pg-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
          originalBlob: blob,
          blob,
          previewUrl,
          width: dstW,
          height: dstH,
          mimeType: 'image/jpeg',
          edited: false,
        });
      },
      'image/jpeg',
      JPEG_QUALITY,
    );
  };

  const acceptStagedPage = () => {
    if (!stagedPage) return;
    if (retakeIndex !== null && pages[retakeIndex]) {
      URL.revokeObjectURL(pages[retakeIndex].previewUrl);
      const next = [...pages];
      next[retakeIndex] = stagedPage;
      setPages(next);
      setRetakeIndex(null);
    } else {
      setPages((prev) => [...prev, stagedPage]);
    }
    setStagedPage(null);
  };

  const discardStagedPage = () => {
    if (stagedPage) {
      URL.revokeObjectURL(stagedPage.previewUrl);
      setStagedPage(null);
    }
  };

  const movePage = (index: number, delta: -1 | 1) => {
    const target = index + delta;
    if (target < 0 || target >= pages.length) return;
    const next = [...pages];
    const [item] = next.splice(index, 1);
    next.splice(target, 0, item);
    setPages(next);
  };

  const removePage = (index: number) => {
    const target = pages[index];
    if (target) URL.revokeObjectURL(target.previewUrl);
    setPages((prev) => prev.filter((_, i) => i !== index));
    if (retakeIndex === index) setRetakeIndex(null);
    if (editingIndex === index) setEditingIndex(null);
  };

  const handleImportFiles = async (fileList: FileList | null) => {
    if (!fileList || !fileList.length) return;
    const files = Array.from(fileList);
    const imported: CapturedPage[] = [];
    for (const file of files) {
      const mime = (file.type || '').toLowerCase();
      const lowerName = file.name.toLowerCase();
      const isPdfOrTiff =
        mime === 'application/pdf' ||
        mime === 'image/tiff' ||
        lowerName.endsWith('.pdf') ||
        lowerName.endsWith('.tif') ||
        lowerName.endsWith('.tiff');

      if (isPdfOrTiff) {
        imported.push({
          id: `pg-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
          originalBlob: file,
          blob: file,
          previewUrl: URL.createObjectURL(file),
          width: 0,
          height: 0,
          mimeType: mime || (lowerName.endsWith('.pdf') ? 'application/pdf' : 'image/tiff'),
          name: file.name,
          edited: false,
        });
        continue;
      }

      try {
        const bmp = await loadOrientedBitmap(file);
        const { blob: uprightBlob, width, height } = await renderEditedPageBlob(bmp, DEFAULT_EDIT_STATE, MAX_LONG_EDGE);
        bmp.close();
        imported.push({
          id: `pg-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
          originalBlob: file,
          blob: uprightBlob,
          previewUrl: URL.createObjectURL(uprightBlob),
          width,
          height,
          mimeType: 'image/jpeg',
          name: file.name,
          edited: false,
        });
      } catch {
        toast.push(`Could not read "${file.name}" as an image.`, 'error');
      }
    }
    if (imported.length) {
      setPages((prev) => [...prev, ...imported]);
    }
    if (importInputRef.current) importInputRef.current.value = '';
  };

  const openEditorForPage = (index: number) => {
    const page = pages[index];
    if (!page) return;
    if (!isEditableImageMime(page.mimeType, page.name)) {
      toast.push('Editing is supported for JPG, PNG, and WEBP images only. PDF and TIFF pages are uploaded as-is.', 'info');
      return;
    }
    setEditingIndex(index);
  };

  const totalRawBytes = pages.reduce((sum, p) => sum + p.blob.size, 0);

  const handleUpload = async () => {
    const activePages = stagedPage && pages.length === 0 ? [stagedPage] : pages;
    if (!activePages.length || uploading) return;

    const cleanBase = (fileNameBase.trim() || defaultFileBaseName(category)).replace(/\.(pdf|jpe?g)$/i, '');
    setUploading(true);
    try {
      let filesToUpload: File[] = [];
      if (outputMode === 'pdf') {
        const pdfDoc = await PDFDocument.create();
        for (const p of activePages) {
          const mime = (p.mimeType || '').toLowerCase();
          if (mime === 'image/tiff' || p.name?.toLowerCase().endsWith('.tif') || p.name?.toLowerCase().endsWith('.tiff')) {
            toast.push('Multipage TIFF files cannot be combined into a PDF directly. Choose "Save as separate images" or use normal file upload.', 'error');
            setUploading(false);
            return;
          }
          const bytes = new Uint8Array(await p.blob.arrayBuffer());
          if (mime === 'application/pdf' || p.name?.toLowerCase().endsWith('.pdf')) {
            const srcPdf = await PDFDocument.load(bytes);
            const copied = await pdfDoc.copyPages(srcPdf, srcPdf.getPageIndices());
            for (const cp of copied) pdfDoc.addPage(cp);
          } else if (mime === 'image/png') {
            const img = await pdfDoc.embedPng(bytes);
            const page = pdfDoc.addPage([img.width, img.height]);
            page.drawImage(img, { x: 0, y: 0, width: img.width, height: img.height });
          } else {
            let jpgBytes = bytes;
            if (mime !== 'image/jpeg') {
              const bmp = await loadOrientedBitmap(p.blob);
              const rendered = await renderEditedPageBlob(bmp, DEFAULT_EDIT_STATE, MAX_LONG_EDGE);
              bmp.close();
              jpgBytes = new Uint8Array(await rendered.blob.arrayBuffer());
            }
            const img = await pdfDoc.embedJpg(jpgBytes);
            const page = pdfDoc.addPage([img.width, img.height]);
            page.drawImage(img, { x: 0, y: 0, width: img.width, height: img.height });
          }
        }
        const pdfBytes = await pdfDoc.save();
        if (pdfBytes.byteLength > effectiveMaxBytes) {
          toast.push(`Combined PDF exceeds ${effectiveMaxMb} MB limit. Remove pages or save as separate images.`, 'error');
          setUploading(false);
          return;
        }
        filesToUpload = [
          new File([pdfBytes.buffer as ArrayBuffer], `${cleanBase}.pdf`, { type: 'application/pdf' }),
        ];
      } else {
        for (const p of activePages) {
          if (p.blob.size > effectiveMaxBytes) {
            toast.push(`Captured image exceeds ${effectiveMaxMb} MB limit.`, 'error');
            setUploading(false);
            return;
          }
        }
        filesToUpload = activePages.map((p, idx) => {
          const suffix = activePages.length > 1 ? ` - Page ${idx + 1}` : '';
          const mime = (p.mimeType || 'image/jpeg').toLowerCase();
          const ext = mime === 'application/pdf' ? 'pdf' : mime === 'image/tiff' ? 'tiff' : mime === 'image/png' ? 'png' : 'jpg';
          return new File([p.blob], `${cleanBase}${suffix}.${ext}`, { type: p.blob.type || 'image/jpeg' });
        });
      }

      await onUploadFiles(filesToUpload, category);
      stopStream();
      cleanupAllFrames();
      onClose();
    } catch (err) {
      toast.push(err instanceof Error ? err.message : 'Could not upload captured document.', 'error');
    } finally {
      setUploading(false);
    }
  };

  const canUpload = (pages.length > 0 || stagedPage !== null) && totalRawBytes <= effectiveMaxBytes;

  return (
    <>
      <Modal
      open={open}
      title="Camera & Scanner Capture"
      subtitle="Capture one or multiple pages using a webcam, rear phone camera, or camera-mode scanner."
      onClose={onClose}
      wide
      footer={
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', width: '100%', flexWrap: 'wrap', gap: '8px' }}>
          <span style={{ fontSize: '11.5px', color: 'var(--muted)' }}>
            {pages.length} page{pages.length === 1 ? '' : 's'} queued · {(totalRawBytes / 1024).toFixed(0)} KB / {effectiveMaxMb} MB max
          </span>
          <div style={{ display: 'flex', gap: '8px' }}>
            <Button variant="ghost" onClick={onClose} disabled={uploading}>
              Cancel
            </Button>
            <Button
              variant="primary"
              disabled={!canUpload || uploading}
              onClick={handleUpload}
              icon={<UploadCloud size={14} />}
            >
              {uploading ? 'Uploading...' : `Upload ${outputMode === 'pdf' ? 'PDF' : pages.length > 1 ? `${pages.length} Images` : 'Photo'}`}
            </Button>
          </div>
        </div>
      }
    >
      <div className="stack">
        {/* Device & Settings Bar */}
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: '10px', alignItems: 'flex-end' }}>
          <div className="field" style={{ flex: '1 1 220px' }}>
            <label htmlFor="capture-device-select">Camera / Scanner device</label>
            <select
              id="capture-device-select"
              className="control"
              value={selectedDeviceId}
              onChange={(e) => handleDeviceChange(e.target.value)}
            >
              {devices.length === 0 && <option value="">Default camera</option>}
              {devices.map((d, idx) => (
                <option key={d.deviceId || idx} value={d.deviceId}>
                  {d.label || `Camera ${idx + 1}`}
                </option>
              ))}
            </select>
          </div>

          <Button
            type="button"
            variant="secondary"
            size="small"
            onClick={() => refreshDevices()}
            icon={<RefreshCw size={13} />}
          >
            Refresh
          </Button>

          <Button
            type="button"
            variant="secondary"
            size="small"
            onClick={() => {
              handleDeviceChange('');
              setFacingMode((m) => (m === 'environment' ? 'user' : 'environment'));
            }}
            icon={<FlipHorizontal2 size={13} />}
          >
            Flip ({facingMode === 'environment' ? 'Rear' : 'Front'})
          </Button>

          <label style={{ display: 'inline-flex', alignItems: 'center', gap: '6px', fontSize: '12px', cursor: 'pointer', paddingBottom: '6px' }}>
            <input
              type="checkbox"
              checked={enhanceScan}
              onChange={(e) => setEnhanceScan(e.target.checked)}
            />
            <Sparkles size={13} /> Enhance scan (B&amp;W)
          </label>
        </div>

        {/* Live Preview or Staged Frame */}
        <div
          style={{
            position: 'relative',
            background: '#0B171B',
            borderRadius: '10px',
            minHeight: '280px',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            overflow: 'hidden',
            padding: '8px',
          }}
        >
          {cameraError ? (
            <div style={{ color: '#FFF', textAlign: 'center', padding: '24px', maxWidth: '460px' }}>
              <AlertTriangle size={28} color="#F59E0B" style={{ marginBottom: '8px' }} />
              <p style={{ margin: '0 0 12px', fontSize: '13px', lineHeight: 1.5 }}>{cameraError}</p>
              <div style={{ display: 'flex', gap: '8px', justifyContent: 'center', flexWrap: 'wrap' }}>
                <Button type="button" size="small" variant="secondary" onClick={startCamera} icon={<RefreshCw size={13} />}>
                  Retry camera
                </Button>
                {onFallbackUpload && (
                  <Button
                    type="button"
                    size="small"
                    variant="primary"
                    onClick={() => {
                      onClose();
                      onFallbackUpload();
                    }}
                    icon={<UploadCloud size={13} />}
                  >
                    Use file upload
                  </Button>
                )}
              </div>
            </div>
          ) : (
            <>
              {stagedPage && (
                <img
                  src={stagedPage.previewUrl}
                  alt="Captured preview"
                  style={{ maxWidth: '100%', maxHeight: '340px', objectFit: 'contain', borderRadius: '6px' }}
                />
              )}
              <video
                ref={videoRef}
                autoPlay
                playsInline
                muted
                onLoadedMetadata={() => setVideoReady(true)}
                onCanPlay={() => setVideoReady(true)}
                style={{
                  display: stagedPage ? 'none' : 'block',
                  width: '100%',
                  maxHeight: '340px',
                  objectFit: 'contain',
                  borderRadius: '6px',
                }}
              />
            </>
          )}
        </div>

        {/* Capture / Retake / Use Photo / Import Controls */}
        <input
          ref={importInputRef}
          type="file"
          multiple
          accept=".jpg,.jpeg,.png,.webp,.pdf,.tif,.tiff,image/jpeg,image/png,image/webp,image/tiff,application/pdf"
          style={{ display: 'none' }}
          onChange={(e) => handleImportFiles(e.target.files)}
        />
        <div style={{ display: 'flex', gap: '10px', justifyContent: 'center', flexWrap: 'wrap' }}>
          {!cameraError && (
            stagedPage ? (
              <>
                <Button type="button" variant="secondary" onClick={discardStagedPage} icon={<RotateCcw size={14} />}>
                  Retake
                </Button>
                <Button type="button" variant="primary" onClick={acceptStagedPage} icon={<Check size={14} />}>
                  {retakeIndex !== null ? `Replace Page ${retakeIndex + 1}` : 'Use photo'}
                </Button>
              </>
            ) : (
              <Button type="button" variant="primary" disabled={starting || !videoReady} onClick={captureFrame} icon={<Camera size={15} />}>
                {starting || !videoReady ? 'Starting camera...' : retakeIndex !== null ? `Capture replacement for Page ${retakeIndex + 1}` : 'Capture'}
              </Button>
            )
          )}
          <Button
            type="button"
            variant="secondary"
            onClick={() => importInputRef.current?.click()}
            icon={<FilePlus2 size={14} />}
          >
            Import image
          </Button>
        </div>

        {/* Captured Pages Strip */}
        {pages.length > 0 && (
          <div style={{ border: '1px solid #E2ECF0', borderRadius: '10px', padding: '12px', background: '#F8FAFC' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '8px' }}>
              <strong style={{ fontSize: '12.5px', color: 'var(--navy)' }}>Captured Pages ({pages.length})</strong>
              <Badge tone="info">{outputMode === 'pdf' ? 'Will combine into 1 PDF' : 'Separate JPEGs'}</Badge>
            </div>
            <div style={{ display: 'flex', gap: '10px', overflowX: 'auto', paddingBottom: '4px' }}>
              {pages.map((p, idx) => (
                <div
                  key={p.id}
                  style={{
                    border: retakeIndex === idx ? '2px solid var(--teal)' : '1px solid #CBD5E1',
                    borderRadius: '8px',
                    padding: '6px',
                    background: '#FFF',
                    minWidth: '132px',
                    display: 'flex',
                    flexDirection: 'column',
                    gap: '6px',
                    alignItems: 'center',
                  }}
                >
                  {isEditableImageMime(p.mimeType, p.name) ? (
                    <button
                      type="button"
                      onClick={() => openEditorForPage(idx)}
                      title={`Edit Page ${idx + 1}`}
                      style={{ padding: 0, border: 0, background: 'transparent', cursor: 'pointer', lineHeight: 0 }}
                    >
                      <img
                        src={p.previewUrl}
                        alt={`Page ${idx + 1}`}
                        style={{ width: '104px', height: '76px', objectFit: 'cover', borderRadius: '4px' }}
                      />
                    </button>
                  ) : (
                    <div
                      onClick={() => openEditorForPage(idx)}
                      style={{
                        width: '104px',
                        height: '76px',
                        borderRadius: '4px',
                        background: '#F1F5F9',
                        display: 'flex',
                        alignItems: 'center',
                        justifyContent: 'center',
                        fontSize: '11px',
                        fontWeight: 600,
                        color: 'var(--muted)',
                        cursor: 'pointer',
                      }}
                    >
                      {p.mimeType.includes('pdf') ? 'PDF' : 'TIFF'}
                    </div>
                  )}
                  <div style={{ display: 'flex', alignItems: 'center', gap: '4px' }}>
                    <span style={{ fontSize: '11px', fontWeight: 600 }}>Page {idx + 1}</span>
                    {p.edited && <Badge tone="info">Edited</Badge>}
                  </div>
                  <div style={{ display: 'flex', gap: '2px', flexWrap: 'wrap', justifyContent: 'center' }}>
                    <button
                      type="button"
                      className="btn btn-ghost btn-small"
                      title={`Edit Page ${idx + 1}`}
                      aria-label={`Edit Page ${idx + 1}`}
                      onClick={() => openEditorForPage(idx)}
                    >
                      <Edit2 size={12} />
                    </button>
                    <button
                      type="button"
                      className="btn btn-ghost btn-small"
                      disabled={idx === 0}
                      title="Move left"
                      onClick={() => movePage(idx, -1)}
                    >
                      <ArrowLeft size={12} />
                    </button>
                    <button
                      type="button"
                      className="btn btn-ghost btn-small"
                      disabled={idx === pages.length - 1}
                      title="Move right"
                      onClick={() => movePage(idx, 1)}
                    >
                      <ArrowRight size={12} />
                    </button>
                    <button
                      type="button"
                      className="btn btn-ghost btn-small"
                      title="Retake page"
                      onClick={() => {
                        setRetakeIndex(idx);
                        discardStagedPage();
                      }}
                    >
                      <RotateCcw size={12} />
                    </button>
                    <button
                      type="button"
                      className="btn btn-ghost btn-small"
                      title="Remove page"
                      onClick={() => removePage(idx)}
                    >
                      <Trash2 size={12} />
                    </button>
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}

        {/* Output Options & File Name */}
        <div className="form-grid three" style={{ gap: '10px' }}>
          <div className="field">
            <label htmlFor="capture-file-name">File name</label>
            <input
              id="capture-file-name"
              className="control"
              value={fileNameBase}
              onChange={(e) => {
                setFileNameBase(e.target.value);
                setFileNameEdited(true);
              }}
            />
          </div>

          {categories && categories.length > 0 && (
            <div className="field">
              <label htmlFor="capture-category">Category</label>
              <select
                id="capture-category"
                className="control"
                value={category}
                onChange={(e) => {
                  setCategory(e.target.value);
                  if (!fileNameEdited) setFileNameBase(defaultFileBaseName(e.target.value));
                }}
              >
                {categories.map((c) => (
                  <option key={c} value={c}>{c}</option>
                ))}
              </select>
            </div>
          )}

          <div className="field">
            <label htmlFor="capture-output-mode">Output format</label>
            <select
              id="capture-output-mode"
              className="control"
              value={outputMode}
              onChange={(e) => setOutputMode(e.target.value as 'pdf' | 'images')}
            >
              <option value="images">Save as separate images (JPEG)</option>
              <option value="pdf">Combine into one PDF</option>
            </select>
          </div>
        </div>

        {totalRawBytes > effectiveMaxBytes && (
          <div style={{ padding: '8px 12px', borderRadius: '8px', background: '#FEF2F2', color: '#991B1B', fontSize: '12px' }}>
            Captured pages exceed the {effectiveMaxMb} MB upload limit. Remove one or more pages before uploading.
          </div>
        )}

        {/* Scanner Honest Guidance */}
        <p style={{ margin: 0, fontSize: '11.5px', color: 'var(--muted)', lineHeight: 1.45 }}>
          <strong>Scanners:</strong> Scanners that appear as a camera in your browser work above. Scanners that require
          TWAIN, WIA, or vendor software cannot be controlled from a browser — scan to a folder (PDF, JPG, or TIFF) and
          use the normal file upload.
        </p>
      </div>
    </Modal>
      {editingIndex !== null && pages[editingIndex] && (
        <PageImageEditor
          open
          pageNumber={editingIndex + 1}
          originalBlob={pages[editingIndex].originalBlob}
          initialState={pages[editingIndex].editState}
          maxUploadBytes={effectiveMaxBytes}
          onCancel={() => setEditingIndex(null)}
          onApply={(result) => {
            setPages((prev) =>
              prev.map((item, idx) => {
                if (idx !== editingIndex) return item;
                URL.revokeObjectURL(item.previewUrl);
                return {
                  ...item,
                  blob: result.blob,
                  previewUrl: URL.createObjectURL(result.blob),
                  width: result.width,
                  height: result.height,
                  mimeType: 'image/jpeg',
                  edited: result.edited,
                  editState: result.editState,
                };
              }),
            );
            setEditingIndex(null);
          }}
        />
      )}
    </>
  );
}
