import { X } from 'lucide-react'
import { useEffect, useId, useRef } from 'react'

const SIZE_CLASSES = {
  sm: 'max-w-md',
  md: 'max-w-lg',
  lg: 'max-w-2xl',
}

export function Modal({
  isOpen,
  onClose,
  title,
  description,
  children,
  size = 'md',
  closeOnBackdrop = true,
}) {
  const dialogRef = useRef(null)
  const titleId = useId()
  const descId = useId()
  const pressedOutsideRef = useRef(false)

  useEffect(() => {
    const dialog = dialogRef.current
    if (!dialog) return

    if (isOpen && !dialog.open) {
      dialog.showModal()
    } else if (!isOpen && dialog.open) {
      dialog.close()
    }
  }, [isOpen])

  useEffect(() => {
    const dialog = dialogRef.current
    if (!dialog) return

    const handleClose = () => {
      dialog.returnValue = ''
      if (isOpen && onClose) {
        onClose()
      }
    }

    const handleCancel = (event) => {
      if (!closeOnBackdrop) {
        event.preventDefault()
      }
    }

    dialog.addEventListener('close', handleClose)
    dialog.addEventListener('cancel', handleCancel)
    return () => {
      dialog.removeEventListener('close', handleClose)
      dialog.removeEventListener('cancel', handleCancel)
    }
  }, [isOpen, onClose, closeOnBackdrop])

  const isPointerOutside = (event, dialog) => {
    const rect = dialog.getBoundingClientRect()
    return (
      event.clientX < rect.left ||
      event.clientX > rect.right ||
      event.clientY < rect.top ||
      event.clientY > rect.bottom
    )
  }

  const handlePointerDown = (event) => {
    const dialog = dialogRef.current
    if (!dialog || !closeOnBackdrop) return
    pressedOutsideRef.current = isPointerOutside(event, dialog)
  }

  const handlePointerUp = (event) => {
    const dialog = dialogRef.current
    if (!dialog || !closeOnBackdrop) return
    if (pressedOutsideRef.current && isPointerOutside(event, dialog)) {
      onClose?.()
    }
    pressedOutsideRef.current = false
  }

  return (
    <dialog
      ref={dialogRef}
      aria-labelledby={title ? titleId : undefined}
      aria-describedby={description ? descId : undefined}
      closedby={closeOnBackdrop ? 'any' : 'none'}
      onPointerDown={handlePointerDown}
      onPointerUp={handlePointerUp}
      className={`m-auto w-[calc(100%-2rem)] ${
        SIZE_CLASSES[size] || SIZE_CLASSES.md
      } rounded-xl border border-slate-200 bg-white p-0 text-slate-900 shadow-xl`}
    >
      {isOpen && (
        <div className="flex flex-col max-h-[90dvh]">
          <div className="flex items-start justify-between gap-4 border-b border-slate-200 px-6 py-4">
            <div>
              {title && (
                <h1 id={titleId} className="text-lg font-semibold text-navy-900">
                  {title}
                </h1>
              )}
              {description && (
                <p id={descId} className="mt-1 text-[13px] font-normal text-slate-500">
                  {description}
                </p>
              )}
            </div>
            <button
              type="button"
              onClick={onClose}
              aria-label="Close modal"
              className="crm-control inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-lg text-slate-400 hover:bg-slate-100 hover:text-slate-700 cursor-pointer"
            >
              <X className="h-4 w-4" aria-hidden="true" />
            </button>
          </div>
          <div className="overflow-y-auto px-6 py-5">{children}</div>
        </div>
      )}
    </dialog>
  )
}
