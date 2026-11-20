export default function classNames(...values) {
  return values
    .flatMap((value) => {
      if (!value) return []
      if (typeof value === 'string') return [value]
      if (typeof value === 'object') {
        return Object.entries(value)
          .filter(([, enabled]) => enabled)
          .map(([name]) => name)
      }
      return []
    })
    .join(' ')
}
