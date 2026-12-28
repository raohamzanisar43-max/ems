import { useCallback, useEffect, useRef, useState } from "react";
import api from "../api/client";

const POLL_MS = 60000;
const URL = "/api/notifications/notifications/";

export default function NotificationBell({ onNew }) {
  const [items, setItems] = useState([]);
  const [open, setOpen] = useState(false);
  const newestId = useRef(0);
  const boxRef = useRef(null);
  const onNewRef = useRef(onNew);
  onNewRef.current = onNew;

  const load = useCallback(async () => {
    try {
      const { data } = await api.get(URL, { params: { page_size: 30 } });
      const list = data.results || data;
      setItems(list);
      const latest = list[0];
      if (latest && latest.id > newestId.current) {
        newestId.current = latest.id;
        if (!latest.is_read) onNewRef.current?.(latest.message);
      }
    } catch {
      // Best-effort: the next poll tries again.
    }
  }, []);

  useEffect(() => {
    load();
    const timer = setInterval(load, POLL_MS);
    return () => clearInterval(timer);
  }, [load]);

  useEffect(() => {
    if (!open) return;
    const close = (e) => {
      if (!boxRef.current?.contains(e.target)) setOpen(false);
    };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, [open]);

  async function markAllRead() {
    try {
      await api.post(`${URL}mark_all_read/`);
      setItems((list) => list.map((n) => ({ ...n, is_read: true })));
    } catch {
      // Stays unread; the user can try again.
    }
  }

  const unread = items.filter((n) => !n.is_read).length;

  return (
    <div className="relative" ref={boxRef}>
      <button
        onClick={() => setOpen((v) => !v)}
        className="w-9 h-9 rounded-xl bg-panel2 border border-line text-ink hover:bg-line transition relative flex items-center justify-center"
        aria-label={unread ? `Notifications, ${unread} unread` : "Notifications"}
        aria-expanded={open}
      >
        <i className="fa-regular fa-bell text-sm"></i>
        {unread > 0 && (
          <span className="absolute -top-1 -right-1 min-w-[18px] h-[18px] px-1 bg-rose text-white text-[10px] font-bold rounded-full flex items-center justify-center">
            {unread > 9 ? "9+" : unread}
          </span>
        )}
      </button>

      {open && (
        <div className="fixed sm:absolute left-4 right-4 sm:left-auto sm:right-0 top-16 sm:top-11 sm:w-80 bg-panel border border-line rounded-xl shadow-xl z-50 overflow-hidden">
          <div className="flex items-center justify-between px-4 py-3 border-b border-line">
            <span className="text-sm font-bold text-ink">Notifications</span>
            {unread > 0 && (
              <button onClick={markAllRead} className="text-xs font-semibold text-signal hover:underline">
                Mark all as read
              </button>
            )}
          </div>
          <div className="max-h-96 overflow-y-auto divide-y divide-line">
            {items.length === 0 ? (
              <p className="px-4 py-6 text-sm text-muted text-center">No notifications yet</p>
            ) : (
              items.map((n) => (
                <div key={n.id} className={`px-4 py-3 ${n.is_read ? "" : "bg-signal/10"}`}>
                  <p className="text-sm text-ink break-words">{n.message}</p>
                  <p className="text-[11px] text-muted mt-1">{new Date(n.created_at).toLocaleString()}</p>
                </div>
              ))
            )}
          </div>
        </div>
      )}
    </div>
  );
}
