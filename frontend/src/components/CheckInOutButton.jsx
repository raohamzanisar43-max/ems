const FACE = "absolute inset-0 flex items-center justify-center gap-2 rounded-lg text-sm font-semibold text-white [backface-visibility:hidden]";

/** One button for both: it flips to "Check out" as soon as the person is checked in. */
export default function CheckInOutButton({ checkedIn, checkedOut, disabled, onClick }) {
  const working = checkedIn && !checkedOut;
  const inLabel = checkedOut ? "Check in again" : "Check in";
  return (
    <button
      type="button"
      onClick={onClick}
      disabled={disabled}
      aria-label={working ? "Check out" : inLabel}
      className="h-10 w-40 shrink-0 rounded-lg [perspective:600px] disabled:cursor-not-allowed disabled:opacity-60 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-signal"
    >
      <span
        aria-hidden="true"
        className={`relative block h-full w-full transition-transform duration-500 motion-reduce:transition-none [transform-style:preserve-3d] ${
          working ? "[transform:rotateX(180deg)]" : ""
        }`}
      >
        <span className={`${FACE} bg-signal hover:bg-primary`}>
          <i className="fa-solid fa-right-to-bracket"></i> {inLabel}
        </span>
        <span className={`${FACE} bg-sidebar [transform:rotateX(180deg)]`}>
          <i className="fa-solid fa-right-from-bracket"></i> Check out
        </span>
      </span>
    </button>
  );
}
