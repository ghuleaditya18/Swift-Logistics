import { useEffect, useRef, useState } from "react";
import { Check, Eraser, PenTool, RotateCcw } from "lucide-react";

import Button from "../common/Button";

function canvasToPngBlob(canvas) {
  return new Promise((resolve) => {
    if (typeof canvas.toBlob === "function") {
      canvas.toBlob((blob) => resolve(blob), "image/png");
      return;
    }
    resolve(null);
  });
}

function SignaturePad({
  savedBlob = null,
  savedPreviewUrl = "",
  disabled = false,
  error = "",
  onSaveSignature,
  onClearSignature,
}) {
  const canvasRef = useRef(null);
  const drawingRef = useRef(false);
  const lastPointRef = useRef(null);

  const [hasStroke, setHasStroke] = useState(Boolean(savedBlob));
  const [localError, setLocalError] = useState("");
  const [savingBlob, setSavingBlob] = useState(false);

  const initCanvasSurface = (canvas) => {
    if (!canvas) return;
    const width = Math.max(280, Math.floor(canvas.clientWidth || 312));
    const height = 176;
    const dpr = Math.min(window.devicePixelRatio || 1, 2);

    canvas.width = width * dpr;
    canvas.height = height * dpr;

    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.fillStyle = "#ffffff";
    ctx.fillRect(0, 0, width, height);
    ctx.strokeStyle = "#111A33";
    ctx.lineWidth = 2.4;
    ctx.lineCap = "round";
    ctx.lineJoin = "round";
  };

  useEffect(() => {
    if (savedBlob) return undefined;
    const canvas = canvasRef.current;
    if (!canvas) return undefined;
    initCanvasSurface(canvas);
    return undefined;
  }, [savedBlob]);

  const getPoint = (event) => {
    const canvas = canvasRef.current;
    if (!canvas) return { x: 0, y: 0 };
    const rect = canvas.getBoundingClientRect();
    const scaleX = rect.width > 0 ? canvas.clientWidth / rect.width : 1;
    const scaleY = rect.height > 0 ? canvas.clientHeight / rect.height : 1;
    return {
      x: (event.clientX - rect.left) * scaleX,
      y: (event.clientY - rect.top) * scaleY,
    };
  };

  const handlePointerDown = (event) => {
    if (disabled || savedBlob) return;
    const canvas = canvasRef.current;
    const ctx = canvas?.getContext("2d");
    if (!canvas || !ctx) return;

    event.preventDefault();
    if (typeof canvas.setPointerCapture === "function") {
      try {
        canvas.setPointerCapture(event.pointerId);
      } catch {
        // Ignore capture errors in synthetic test environments
      }
    }

    const pt = getPoint(event);
    drawingRef.current = true;
    lastPointRef.current = pt;

    ctx.beginPath();
    ctx.arc(pt.x, pt.y, 1.2, 0, Math.PI * 2);
    ctx.fillStyle = "#111A33";
    ctx.fill();

    setHasStroke(true);
    setLocalError("");
  };

  const handlePointerMove = (event) => {
    if (!drawingRef.current || disabled || savedBlob) return;
    const canvas = canvasRef.current;
    const ctx = canvas?.getContext("2d");
    if (!canvas || !ctx || !lastPointRef.current) return;

    event.preventDefault();
    const pt = getPoint(event);
    ctx.beginPath();
    ctx.moveTo(lastPointRef.current.x, lastPointRef.current.y);
    ctx.lineTo(pt.x, pt.y);
    ctx.stroke();
    lastPointRef.current = pt;
  };

  const handlePointerEnd = (event) => {
    if (!drawingRef.current) return;
    drawingRef.current = false;
    lastPointRef.current = null;
    const canvas = canvasRef.current;
    if (canvas && typeof canvas.releasePointerCapture === "function") {
      try {
        canvas.releasePointerCapture(event.pointerId);
      } catch {
        // Ignore
      }
    }
  };

  const handleClear = () => {
    if (disabled) return;
    const canvas = canvasRef.current;
    if (canvas) {
      initCanvasSurface(canvas);
    }
    setHasStroke(false);
    setLocalError("");
    onClearSignature?.();
  };

  const handleSave = async () => {
    if (disabled || savingBlob) return;
    if (!hasStroke) {
      setLocalError("Draw the receiver's signature before saving.");
      return;
    }

    const canvas = canvasRef.current;
    if (!canvas) {
      setLocalError("Signature pad is unavailable.");
      return;
    }

    try {
      setSavingBlob(true);
      setLocalError("");
      const blob = await canvasToPngBlob(canvas);
      if (!blob || blob.size === 0) {
        setLocalError("Unable to export signature image. Please draw again.");
        return;
      }
      const file = new File([blob], "signature.png", { type: "image/png" });
      onSaveSignature?.(file);
    } finally {
      setSavingBlob(false);
    }
  };

  const displayedError = localError || error;

  return (
    <div className="space-y-2.5">
      <div className="flex items-center justify-between gap-2">
        <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-[#111A33]">
          <PenTool size={14} className="text-[#3144D3]" aria-hidden="true" />
          <span>Draw Receiver Signature</span>
        </span>
        {savedBlob && (
          <span className="inline-flex items-center gap-1 rounded-full border border-emerald-200 bg-emerald-50 px-2 py-0.5 text-xs font-semibold text-emerald-700">
            <Check size={12} aria-hidden="true" />
            <span>Saved (PNG)</span>
          </span>
        )}
      </div>

      {savedBlob && savedPreviewUrl ? (
        <div className="space-y-2.5 rounded-xl border border-emerald-200 bg-slate-50 p-3">
          <div className="overflow-hidden rounded-lg border border-slate-200 bg-white p-2">
            <img
              src={savedPreviewUrl}
              alt="Saved receiver signature preview"
              className="mx-auto max-h-40 w-full object-contain"
            />
          </div>
          <div className="flex justify-end">
            <Button
              type="button"
              size="small"
              variant="secondary"
              disabled={disabled}
              onClick={handleClear}
            >
              <RotateCcw size={14} aria-hidden="true" />
              <span>Redraw Signature</span>
            </Button>
          </div>
        </div>
      ) : (
        <div className="space-y-2.5">
          <div
            className={`overflow-hidden rounded-xl border bg-white ${
              displayedError ? "border-red-400" : "border-slate-300"
            }`}
          >
            <canvas
              ref={canvasRef}
              aria-label="Signature canvas"
              onPointerDown={handlePointerDown}
              onPointerMove={handlePointerMove}
              onPointerUp={handlePointerEnd}
              onPointerCancel={handlePointerEnd}
              style={{ touchAction: "none" }}
              className="block h-44 w-full cursor-crosshair bg-white"
            />
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="text-xs text-slate-600">
              Sign inside the box with your finger or mouse.
            </p>
            <div className="flex items-center gap-2">
              <Button
                type="button"
                size="small"
                variant="secondary"
                disabled={disabled || savingBlob}
                onClick={handleClear}
              >
                <Eraser size={14} aria-hidden="true" />
                <span>Clear Signature</span>
              </Button>
              <Button
                type="button"
                size="small"
                variant="primary"
                loading={savingBlob}
                disabled={disabled || savingBlob}
                onClick={handleSave}
              >
                <Check size={14} aria-hidden="true" />
                <span>Save Signature</span>
              </Button>
            </div>
          </div>
        </div>
      )}

      {displayedError && (
        <p role="alert" className="form-field__error">
          {displayedError}
        </p>
      )}
    </div>
  );
}

export default SignaturePad;
