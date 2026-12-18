/* eslint-disable @next/next/no-img-element */
/** Brand mark: the supplied Datra logo (public/logo.jpg), cropped to the symbol. */
export function LogoMark({ size = 20, className = "" }: { size?: number; className?: string }) {
  return (
    <span className={`relative inline-block shrink-0 overflow-hidden rounded-[22%] ${className}`} style={{ width: size, height: size }} aria-hidden="true">
      <img src="/logo.jpg" alt="" className="absolute left-1/2 top-1/2 max-w-none -translate-x-1/2 -translate-y-1/2" style={{ width: "210%" }} draggable={false} />
    </span>
  );
}

export function Wordmark() {
  return (
    <span className="flex items-center gap-gutter-sm">
      <LogoMark size={26} />
      <span className="font-headline text-title-lg tracking-tight text-on-surface">Datra</span>
    </span>
  );
}
