const icons = {
  pin: (
    <>
      <path d="M20 10c0 5-8 12-8 12S4 15 4 10a8 8 0 1 1 16 0Z" />
      <circle cx="12" cy="10" r="2.6" />
    </>
  ),
  bag: (
    <>
      <path d="M5 7h14l2 14H3L5 7Z" />
      <path d="M8 10V6a4 4 0 1 1 8 0v4" />
    </>
  ),
  star: (
    <>
      <path d="m12 2 3 6.3 7 1-5 5 1 7-6-3.4L6 21l1-7-5-5 7-1 3-6Z" />
    </>
  ),
  clock: (
    <>
      <circle cx="12" cy="12" r="9" />
      <path d="M12 7v5l3 2" />
    </>
  ),
  chili: (
    <>
      <path d="M3 19c9 0 7-9 12-11 5-2 8 4 4 8-4 5-12 6-16 3ZM14 9l5 5m-1-6c-1-4 3-5 3-5" />
    </>
  ),
  check: (
    <>
      <path d="m5 12 4 4L19 6" />
    </>
  ),
  shield: (
    <>
      <path d="m12 2 8 3v7c0 6-8 10-8 10S4 18 4 12V5l8-3Z" />
      <path d="m8.5 12 2 2 5-5" />
    </>
  ),
  plus: (
    <>
      <path d="M5 12h14m-7-7v14" />
    </>
  ),
  minus: (
    <>
      <path d="M5 12h14" />
    </>
  ),
  phone: (
    <>
      <rect x="6" y="2" width="12" height="20" rx="2" />
      <path d="M11 18h2" />
    </>
  ),
  reset: (
    <>
      <path d="M3 4v6h6M4 9a9 9 0 1 1 1 9" />
    </>
  ),
  info: (
    <>
      <circle cx="12" cy="12" r="9" />
      <path d="M12 11v5m0-9v.2" />
    </>
  ),
  close: (
    <>
      <path d="m6 6 12 12M6 18 18 6" />
    </>
  ),
  trace: (
    <>
      <path d="m8 5-6 7 6 7M16 5l6 7-6 7m-3-15-2 16" />
    </>
  ),
  send: (
    <>
      <path d="M12 20V4m-7 7 7-7 7 7" />
    </>
  ),
  arrow: (
    <>
      <path d="M4 12h16m-7-7 7 7-7 7" />
    </>
  ),
  swap: (
    <>
      <path d="M3 7h17l-4-4M21 17H4l4 4" />
    </>
  ),
  down: (
    <>
      <path d="m6 9 6 6 6-6" />
    </>
  ),
  leaf: (
    <>
      <path d="M5 18C-2 4 14 7 20 3c0 17-8 18-15 15Zm-2 3 12-11" />
    </>
  ),
}
export function Icon({ name }: { name: keyof typeof icons }) {
  return (
    <svg
      aria-hidden="true"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeLinecap="round"
      strokeLinejoin="round"
      strokeWidth="1.8"
    >
      {icons[name]}
    </svg>
  )
}
export function Logo() {
  return (
    <span className="mark" aria-hidden="true">
      <img width="100%" height="100%" alt="" src="/genie.svg" />
    </span>
  )
}
