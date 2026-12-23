import { useState, useEffect, useRef } from 'react';
import { useNavigate } from 'react-router-dom';
import { Search, Command, ArrowRight, CornerDownLeft, Sparkles } from 'lucide-react';
import { APP_ROUTES, RouteConfig } from '../../routes/config';
import { useTabStore } from '../../store/tabStore';
import { audit_api } from '../../api/audit';
import { matchesSearch } from '../../utils/search';
import api from '../../api/axios';

interface Hit { group: string; title: string; sub: string; path: string }

interface CommandPaletteProps {
  isOpen: boolean;
  onClose: () => void;
}

export default function CommandPalette({ isOpen, onClose }: CommandPaletteProps) {
  const navigate = useNavigate();
  const addTab = useTabStore((s) => s.addTab);
  const [search, setSearch] = useState('');
  const [selectedIndex, setSelectedIndex] = useState(0);
  const containerRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  // Records (PO, vendor, item, GRN, batch, sample, plant) the server says this user may see
  const [hits, setHits] = useState<Hit[]>([]);
  const [searching, setSearching] = useState(false);
  useEffect(() => {
    setHits([]);
    const q = search.trim();
    if (!isOpen || q.length < 2) return setSearching(false);
    setSearching(true);
    let stale = false;
    const t = setTimeout(() => api.get('/search', { params: { q } })
      .then((r) => { if (!stale) setHits(r.data.flatMap((g: any) => g.items.map((i: any) => ({ ...i, group: g.group })))); })
      .catch(() => {}).finally(() => { if (!stale) setSearching(false); }), 250);
    return () => { stale = true; clearTimeout(t); };
  }, [search, isOpen]);

  // Filter routes based on search
  const filteredRoutes = APP_ROUTES.filter((route) => {
    if (!route.title || !route.path) return false;
    const titleMatch = matchesSearch(search, route.title);
    const pathMatch = matchesSearch(search, route.path);
    const idMatch = route.id.includes(search);
    return titleMatch || pathMatch || idMatch;
  }).filter((r) => !r.path.includes(':')).slice(0, search.trim().length < 2 ? 8 : 4);
  const total = hits.length + filteredRoutes.length;
  const openHit = (h: Hit) => { navigate(h.path); onClose(); }; // limit results for speed and design

  // Keyboard navigation inside the palette
  useEffect(() => {
    if (!isOpen) return;

    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'ArrowDown') {
        e.preventDefault();
        setSelectedIndex((prev) => (prev + 1) % Math.max(1, total));
      } else if (e.key === 'ArrowUp') {
        e.preventDefault();
        setSelectedIndex((prev) => (prev - 1 + total) % Math.max(1, total));
      } else if (e.key === 'Enter') {
        e.preventDefault();
        if (hits[selectedIndex]) openHit(hits[selectedIndex]);
        else if (filteredRoutes[selectedIndex - hits.length]) handleSelect(filteredRoutes[selectedIndex - hits.length]);
      } else if (e.key === 'Escape') {
        e.preventDefault();
        onClose();
      }
    };

    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [isOpen, filteredRoutes, hits, selectedIndex]);

  useEffect(() => { document.getElementById(`hit-${selectedIndex}`)?.scrollIntoView({ block: 'nearest' }); }, [selectedIndex]);

  // Focus input on open
  useEffect(() => {
    if (isOpen) {
      setSearch('');
      setSelectedIndex(0);
      setTimeout(() => {
        inputRef.current?.focus();
      }, 50);
    }
  }, [isOpen]);

  const handleSelect = (route: RouteConfig) => {
    addTab({ id: route.path, title: route.title, path: route.path });
    audit_api.log({
      action: 'OPEN',
      module: route.title,
      details: `Opened via Command Palette (Shortcut)`
    });
    navigate(route.path);
    onClose();
  };

  if (!isOpen) return null;

  return (
    <div className="fixed inset-0 z-[20000] flex items-start justify-center pt-[15vh] px-4 bg-slate-950/40 backdrop-blur-md animate-in fade-in duration-200">
      <div 
        ref={containerRef}
        className="bg-white w-full max-w-2xl rounded-3xl shadow-2xl overflow-hidden border border-slate-200/80 animate-in zoom-in-95 duration-200 flex flex-col max-h-[60vh] focus-within:ring-4 focus-within:ring-yellow-500/10 transition-all"
      >
        {/* Search input container */}
        <div className="flex items-center gap-3 px-5 py-4 border-b border-slate-100 bg-slate-50/50">
          <Search className="text-slate-400 shrink-0" size={20} />
          <input
            ref={inputRef}
            type="text"
            placeholder="PO, vendor, item, GRN, sample, pilot lot, batch, plant or screen…"
            aria-label="Global search"
            className="flex-1 bg-transparent border-0 outline-none text-slate-800 placeholder-slate-400 font-medium text-[15px]"
            value={search}
            onChange={(e) => {
              setSearch(e.target.value);
              setSelectedIndex(0);
            }}
          />
          {search && (
            <button type="button" aria-label="Clear search" className="text-slate-400 hover:text-slate-700 px-1" onClick={() => { setSearch(''); setSelectedIndex(0); inputRef.current?.focus(); }}>
              <i className="fas fa-times-circle" />
            </button>
          )}
          <div className="flex items-center gap-1.5 px-2.5 py-1 rounded-xl bg-white border border-slate-200 shadow-sm shrink-0">
            <kbd className="text-[10px] font-mono font-bold text-slate-400">ESC</kbd>
            <span className="text-[9px] font-bold text-slate-400 uppercase tracking-tighter">to close</span>
          </div>
        </div>

        {/* Results */}
        <div className="flex-1 overflow-y-auto py-2">
          {hits.map((h, i) => (
            <div key={h.group + h.path + h.title + i} className="px-2">
              {(i === 0 || hits[i - 1].group !== h.group) && <div className="px-3 pt-2 pb-1 text-[10px] font-bold text-slate-400 uppercase tracking-widest">{h.group}</div>}
              <button type="button" id={`hit-${i}`} onClick={() => openHit(h)} onMouseEnter={() => setSelectedIndex(i)}
                className={`w-full text-left px-3.5 py-2 rounded-xl ${i === selectedIndex ? 'bg-yellow-50 text-slate-900' : 'text-slate-600'}`}>
                <span className="block text-[13px] font-semibold truncate">{h.title}</span>
                <span className="block text-[11px] text-slate-400 truncate">{h.sub}</span>
              </button>
            </div>
          ))}
          {searching && <p className="px-5 py-2 text-xs text-slate-400">Searching…</p>}
          {filteredRoutes.length > 0 ? (
            <div className="space-y-0.5 px-2">
              <div className="px-3 py-1.5 text-[10px] font-bold text-slate-400 uppercase tracking-widest flex items-center gap-1.5">
                <Sparkles size={12} className="text-yellow-500" />
                Forms & Transactions ({filteredRoutes.length})
              </div>
              {filteredRoutes.map((route, idx) => {
                const isSelected = idx + hits.length === selectedIndex;
                return (
                  <div
                    key={route.id}
                    onClick={() => handleSelect(route)}
                    id={`hit-${idx + hits.length}`}
                    onMouseEnter={() => setSelectedIndex(idx + hits.length)}
                    className={`flex items-center justify-between px-3.5 py-3 rounded-2xl cursor-pointer transition-all duration-150 ${
                      isSelected 
                        ? 'bg-yellow-50 text-slate-900 border-l-4 border-yellow-500 pl-2.5 font-bold shadow-sm' 
                        : 'text-slate-600 hover:bg-slate-50/80 font-semibold'
                    }`}
                  >
                    <div className="flex items-center gap-3.5 min-w-0">
                      <div className={`w-8 h-8 rounded-xl flex items-center justify-center font-bold text-[10px] font-mono shrink-0 transition-colors ${
                        isSelected ? 'bg-yellow-200 text-yellow-800' : 'bg-slate-100 text-slate-500'
                      }`}>
                        {route.id}
                      </div>
                      <div className="min-w-0">
                        <p className="text-[13px] leading-tight truncate">{route.title}</p>
                        <p className="text-[9px] text-slate-400 font-mono tracking-tighter truncate mt-0.5">{route.path}</p>
                      </div>
                    </div>
                    {isSelected && (
                      <div className="flex items-center gap-1.5 text-[10px] text-yellow-700 bg-yellow-100/50 px-2 py-0.5 rounded-lg shrink-0 font-bold font-mono">
                        <span>Go</span>
                        <CornerDownLeft size={10} />
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          ) : hits.length || searching ? null : (
            <div className="p-8 text-center text-slate-400">
              <Command size={32} className="mx-auto mb-2 opacity-30" />
              <p className="text-sm font-semibold">Nothing found</p>
              <p className="text-[10px] mt-1 uppercase tracking-widest opacity-60">Try searching for "item", "bill", "salary" or "reports"</p>
            </div>
          )}
        </div>

        {/* Footer shortcuts helper */}
        <div className="bg-slate-50 border-t border-slate-100 px-5 py-3.5 flex items-center justify-between text-[10px] font-bold text-slate-400 uppercase tracking-wider shrink-0">
          <div className="flex items-center gap-4">
            <span className="flex items-center gap-1">
              <kbd className="px-1.5 py-0.5 bg-white border border-slate-200 rounded shadow-sm font-mono text-[9px] text-slate-500">↑↓</kbd>
              Navigate
            </span>
            <span className="flex items-center gap-1">
              <kbd className="px-1.5 py-0.5 bg-white border border-slate-200 rounded shadow-sm font-mono text-[9px] text-slate-500">Enter</kbd>
              Select
            </span>
          </div>
          <span className="text-yellow-600 flex items-center gap-1 font-black">
            Nutribray Command Center
          </span>
        </div>
      </div>
    </div>
  );
}
