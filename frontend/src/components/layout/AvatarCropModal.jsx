import { ZoomIn } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { Button } from '../ui/Button'
import { Modal } from '../ui/Modal'

const VIEWPORT_SIZE = 240
const OUTPUT_SIZE = 512

export function AvatarCropModal({ isOpen, imageUrl, fileName, onCancel, onConfirm }) {
  const [zoom, setZoom] = useState(1)
  const [offset, setOffset] = useState({ x: 0, y: 0 })
  const [dragging, setDragging] = useState(false)
  const [naturalSize, setNaturalSize] = useState({ w: 0, h: 0 })
  const [exporting, setExporting] = useState(false)

  const imgRef = useRef(null)
  const dragStartRef = useRef({ x: 0, y: 0, ox: 0, oy: 0 })
  const previewCanvasRef = useRef(null)

  const handleImageLoad = (event) => {
    const { naturalWidth, naturalHeight } = event.currentTarget
    setNaturalSize({ w: naturalWidth, h: naturalHeight })
    setZoom(1)
    setOffset({ x: 0, y: 0 })
  }

  // Draw live circular preview
  useEffect(() => {
    const canvas = previewCanvasRef.current
    const img = imgRef.current
    if (!canvas || !img || !naturalSize.w || !naturalSize.h) return

    const ctx = canvas.getContext('2d')
    if (!ctx) return

    const size = canvas.width
    const baseScale = Math.max(
      VIEWPORT_SIZE / naturalSize.w,
      VIEWPORT_SIZE / naturalSize.h
    )
    const drawScale = baseScale * zoom * (size / VIEWPORT_SIZE)
    const drawW = naturalSize.w * drawScale
    const drawH = naturalSize.h * drawScale
    const drawX = (size - drawW) / 2 + offset.x * (size / VIEWPORT_SIZE)
    const drawY = (size - drawH) / 2 + offset.y * (size / VIEWPORT_SIZE)

    ctx.clearRect(0, 0, size, size)
    ctx.fillStyle = '#f1f5f9'
    ctx.fillRect(0, 0, size, size)
    ctx.drawImage(img, drawX, drawY, drawW, drawH)
  }, [zoom, offset, naturalSize])

  const handlePointerDown = (event) => {
    event.preventDefault()
    event.currentTarget.setPointerCapture(event.pointerId)
    setDragging(true)
    dragStartRef.current = {
      x: event.clientX,
      y: event.clientY,
      ox: offset.x,
      oy: offset.y,
    }
  }

  const handlePointerMove = (event) => {
    if (!dragging) return
    const dx = event.clientX - dragStartRef.current.x
    const dy = event.clientY - dragStartRef.current.y
    setOffset({
      x: dragStartRef.current.ox + dx,
      y: dragStartRef.current.oy + dy,
    })
  }

  const handlePointerUp = () => {
    setDragging(false)
  }

  const handleConfirm = () => {
    const img = imgRef.current
    if (!img || !naturalSize.w || !naturalSize.h) return
    setExporting(true)

    const outCanvas = document.createElement('canvas')
    outCanvas.width = OUTPUT_SIZE
    outCanvas.height = OUTPUT_SIZE
    const ctx = outCanvas.getContext('2d')
    if (!ctx) {
      setExporting(false)
      return
    }

    const baseScale = Math.max(
      VIEWPORT_SIZE / naturalSize.w,
      VIEWPORT_SIZE / naturalSize.h
    )
    const ratio = OUTPUT_SIZE / VIEWPORT_SIZE
    const drawScale = baseScale * zoom * ratio
    const drawW = naturalSize.w * drawScale
    const drawH = naturalSize.h * drawScale
    const drawX = (OUTPUT_SIZE - drawW) / 2 + offset.x * ratio
    const drawY = (OUTPUT_SIZE - drawH) / 2 + offset.y * ratio

    ctx.fillStyle = '#ffffff'
    ctx.fillRect(0, 0, OUTPUT_SIZE, OUTPUT_SIZE)
    ctx.drawImage(img, drawX, drawY, drawW, drawH)

    outCanvas.toBlob(
      (blob) => {
        setExporting(false)
        if (!blob) return
        const croppedFile = new File(
          [blob],
          fileName ? `cropped_${fileName.replace(/\.[^.]+$/, '')}.png` : 'avatar.png',
          { type: 'image/png' }
        )
        onConfirm(croppedFile)
      },
      'image/png',
      0.92
    )
  }

  const baseScale =
    naturalSize.w && naturalSize.h
      ? Math.max(VIEWPORT_SIZE / naturalSize.w, VIEWPORT_SIZE / naturalSize.h)
      : 1

  return (
    <Modal isOpen={isOpen} onClose={onCancel} title="Crop Profile Picture" size="sm">
      <div className="space-y-4">
        <div className="flex flex-col items-center gap-4">
          {/* Interactive square 1:1 crop viewport */}
          <div
            onPointerDown={handlePointerDown}
            onPointerMove={handlePointerMove}
            onPointerUp={handlePointerUp}
            onPointerCancel={handlePointerUp}
            className="relative overflow-hidden rounded-xl border border-slate-300 bg-slate-100 select-none touch-none cursor-grab active:cursor-grabbing"
            style={{ width: VIEWPORT_SIZE, height: VIEWPORT_SIZE }}
          >
            {imageUrl && (
              <img
                ref={imgRef}
                src={imageUrl}
                alt="Crop source"
                draggable={false}
                onLoad={handleImageLoad}
                className="pointer-events-none absolute left-1/2 top-1/2 max-w-none"
                style={{
                  transform: `translate(-50%, -50%) translate(${offset.x}px, ${offset.y}px) scale(${
                    baseScale * zoom
                  })`,
                  transformOrigin: 'center center',
                }}
              />
            )}
            {/* Subtle circular crop guide */}
            <div
              aria-hidden="true"
              className="pointer-events-none absolute inset-0 rounded-full ring-2 ring-white/90 shadow-[0_0_0_9999px_rgba(17,26,51,0.35)]"
            />
          </div>

          <div className="flex w-full items-center gap-3 px-1">
            <ZoomIn className="h-4 w-4 shrink-0 text-slate-500" aria-hidden="true" />
            <input
              type="range"
              min="1"
              max="3"
              step="0.05"
              value={zoom}
              onChange={(event) => setZoom(Number(event.target.value))}
              aria-label="Zoom"
              className="h-1.5 flex-1 accent-orange-600 cursor-pointer"
            />
            <span className="w-10 text-right text-xs font-medium text-slate-600">
              {zoom.toFixed(1)}x
            </span>
          </div>

          {/* Live circular preview */}
          <div className="flex items-center gap-3 rounded-lg border border-slate-200 bg-slate-50 px-3 py-2">
            <canvas
              ref={previewCanvasRef}
              width={64}
              height={64}
              className="h-10 w-10 rounded-full ring-1 ring-slate-300"
            />
            <span className="text-xs text-slate-600">
              Drag to reposition. Live preview shown on the left.
            </span>
          </div>
        </div>

        <div className="flex justify-end gap-2 border-t border-slate-100 pt-3">
          <Button type="button" variant="secondary" onClick={onCancel} disabled={exporting}>
            Cancel
          </Button>
          <Button type="button" variant="accent" onClick={handleConfirm} loading={exporting}>
            Confirm Crop
          </Button>
        </div>
      </div>
    </Modal>
  )
}
