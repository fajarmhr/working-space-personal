import { useEffect, useRef, useState } from 'react'
import type { monaco } from '../lib/compare-editor'

const BASE_FONT = 12
const clampFont = (size: number) => Math.max(8, Math.min(32, size))
type Gesture = Event & { scale: number }

export function useCompareViewport(editor: monaco.editor.IStandaloneDiffEditor | null) {
  const section = useRef<HTMLElement>(null)
  const [fullscreen, setFullscreen] = useState(false)
  const [fontSize, setFontSize] = useState(BASE_FONT)
  const font = useRef(BASE_FONT)
  const [error, setError] = useState('')
  const lineHeight = Math.max(20, Math.round(fontSize * 2))

  function zoom(size: number) {
    font.current = clampFont(size)
    setFontSize(Math.round(font.current * 10) / 10)
  }

  useEffect(() => {
    const node = section.current
    if (!node) return
    let gestureFont = BASE_FONT
    let gesturing = false
    const wheel = (event: WheelEvent) => {
      if (!event.ctrlKey || !Number.isFinite(event.deltaY) || !event.deltaY) return
      event.preventDefault()
      event.stopPropagation()
      if (gesturing) return
      const delta =
        event.deltaY * (event.deltaMode === 1 ? 16 : event.deltaMode === 2 ? node.clientHeight : 1)
      zoom(font.current * Math.exp(-Math.max(-1000, Math.min(1000, delta)) * 0.002))
    }
    const gestureStart = (event: Event) => {
      event.preventDefault()
      gestureFont = font.current
      gesturing = true
    }
    const gestureChange = (event: Event) => {
      event.preventDefault()
      const scale = (event as Gesture).scale
      if (gesturing && Number.isFinite(scale) && scale > 0) zoom(gestureFont * scale)
    }
    const gestureEnd = () => {
      gesturing = false
    }
    const changed = () => setFullscreen(document.fullscreenElement === node)
    node.addEventListener('wheel', wheel, { capture: true, passive: false })
    node.addEventListener('gesturestart', gestureStart, { passive: false })
    node.addEventListener('gesturechange', gestureChange, { passive: false })
    node.addEventListener('gestureend', gestureEnd)
    document.addEventListener('fullscreenchange', changed)
    return () => {
      node.removeEventListener('wheel', wheel, true)
      node.removeEventListener('gesturestart', gestureStart)
      node.removeEventListener('gesturechange', gestureChange)
      node.removeEventListener('gestureend', gestureEnd)
      document.removeEventListener('fullscreenchange', changed)
    }
  }, [])

  useEffect(() => {
    editor?.getOriginalEditor().updateOptions({ fontSize, lineHeight, mouseWheelZoom: false })
    editor?.getModifiedEditor().updateOptions({ fontSize, lineHeight, mouseWheelZoom: false })
    editor?.layout()
  }, [editor, fontSize, lineHeight, fullscreen])

  async function toggleFullscreen() {
    try {
      if (document.fullscreenElement === section.current) await document.exitFullscreen()
      else if (section.current?.requestFullscreen) await section.current.requestFullscreen()
      else
        throw new Error(
          'Fullscreen belum didukung browser ini. Gunakan F11 untuk layar penuh browser.',
        )
      setError('')
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Fullscreen belum dapat dibuka.')
    }
  }

  return {
    section,
    fullscreen,
    toggleFullscreen,
    fontSize,
    lineHeight,
    zoom,
    zoomIn: () => zoom(font.current + 1),
    zoomOut: () => zoom(font.current - 1),
    resetZoom: () => zoom(BASE_FONT),
    percent: Math.round((fontSize / BASE_FONT) * 100),
    error,
  }
}
