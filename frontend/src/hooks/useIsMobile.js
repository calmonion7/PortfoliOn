import { useSyncExternalStore } from 'react'

const QUERY = '(max-width: 768px)'

function subscribe(onChange) {
  const mq = window.matchMedia(QUERY)
  mq.addEventListener('change', onChange)
  return () => mq.removeEventListener('change', onChange)
}

const getSnapshot = () => window.matchMedia(QUERY).matches

export default function useIsMobile() {
  return useSyncExternalStore(subscribe, getSnapshot)
}
