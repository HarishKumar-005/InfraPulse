import { useId, useRef, type ComponentProps } from 'react'
import { Button, Dialog } from './Primitives'

/** Touch and narrow layouts need extra protection against accidental completion. */
export function ConfirmAction({ record, onConfirm, ...button }: ComponentProps<typeof Button> & {
  record: string
  onConfirm: () => void
}) {
  const dialog = useRef<HTMLDialogElement>(null)
  const id = useId()
  const detail = 'Confirm physical work is complete. Photos must still be submitted separately.'
  function ask() {
    if (!window.matchMedia?.('(pointer: coarse), (max-width: 1023px)').matches) {
      onConfirm()
    } else if (typeof dialog.current?.showModal === 'function') {
      dialog.current.showModal()
    } else if (window.confirm(record + ' — ' + detail)) {
      onConfirm()
    }
  }
  return <>
    <Button {...button} onClick={ask} />
    <Dialog ref={dialog} aria-labelledby={id} className="w-full max-w-md p-5">
      <h2 className="font-semibold" id={id}>{record}</h2>
      <p className="my-4">{detail}</p>
      <div className="flex flex-wrap justify-end gap-2">
        <Button variant="secondary" onClick={() => dialog.current?.close()}>Cancel</Button>
        <Button variant="primary" disabled={button.disabled} onClick={() => {
          dialog.current?.close()
          onConfirm()
        }}>Confirm</Button>
      </div>
    </Dialog>
  </>
}
