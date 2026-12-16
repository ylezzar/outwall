interface ScoutWingMarkProps {
  className?: string;
}

export function ScoutWingMark({ className = "h-6 w-6" }: ScoutWingMarkProps) {
  return (
    <svg
      viewBox="0 0 32 32"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      className={className}
      aria-hidden="true"
    >
      <path
        d="M15.2 26L5.5 9.5L13.6 13.8L15.2 26Z"
        fill="currentColor"
        className="text-slate-200"
      />
      <path
        d="M16.8 26L26.5 9.5L18.4 13.8L16.8 26Z"
        fill="currentColor"
        className="text-emerald-400"
      />
      <path
        d="M16 5.5L12.5 11.4L16 14.5L19.5 11.4L16 5.5Z"
        fill="currentColor"
        className="text-slate-400"
      />
    </svg>
  );
}
