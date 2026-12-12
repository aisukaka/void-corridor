import React, { useEffect, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";

interface FloatingMenuProps {
  open: boolean;
  anchorRef: React.RefObject<HTMLElement | null>;
  onClose: () => void;
  align?: "left" | "right";
  widthClassName?: string;
  className?: string;
  children: React.ReactNode;
}

export const FloatingMenu: React.FC<FloatingMenuProps> = ({
  open,
  anchorRef,
  onClose,
  align = "left",
  widthClassName = "w-72",
  className = "",
  children,
}) => {
  const menuRef = useRef<HTMLDivElement | null>(null);
  const [coords, setCoords] = useState<{ top: number; left: number; ready: boolean }>({
    top: 0,
    left: 0,
    ready: false,
  });

  useLayoutEffect(() => {
    if (!open) {
      setCoords((prev) => (prev.ready ? { ...prev, ready: false } : prev));
      return;
    }

    const updatePosition = () => {
      const anchor = anchorRef.current;
      const menu = menuRef.current;
      if (!anchor || !menu) return;

      const anchorRect = anchor.getBoundingClientRect();
      const menuRect = menu.getBoundingClientRect();
      const vw = window.innerWidth;
      const vh = window.innerHeight;
      const margin = 12;
      const gap = 6;

      let left =
        align === "right" ? anchorRect.right - menuRect.width : anchorRect.left;

      if (left + menuRect.width > vw - margin) {
        left = vw - menuRect.width - margin;
      }
      if (left < margin) {
        left = margin;
      }

      let top = anchorRect.bottom + gap;
      if (top + menuRect.height > vh - margin && anchorRect.top - menuRect.height - gap >= margin) {
        top = anchorRect.top - menuRect.height - gap;
      }

      setCoords({ top, left, ready: true });
    };

    updatePosition();
    window.addEventListener("resize", updatePosition);
    window.addEventListener("scroll", updatePosition, true);
    return () => {
      window.removeEventListener("resize", updatePosition);
      window.removeEventListener("scroll", updatePosition, true);
    };
  }, [open, anchorRef, align]);

  useEffect(() => {
    if (!open) return;

    const handlePointerDown = (e: MouseEvent) => {
      const target = e.target as Node | null;
      if (!target) return;
      if (menuRef.current?.contains(target)) return;
      if (anchorRef.current?.contains(target)) return;
      onClose();
    };

    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        onClose();
      }
    };

    document.addEventListener("mousedown", handlePointerDown);
    document.addEventListener("keydown", handleKeyDown);
    return () => {
      document.removeEventListener("mousedown", handlePointerDown);
      document.removeEventListener("keydown", handleKeyDown);
    };
  }, [open, anchorRef, onClose]);

  if (!open || typeof document === "undefined") return null;

  return createPortal(
    <div
      ref={menuRef}
      role="menu"
      style={{
        position: "fixed",
        top: `${coords.top}px`,
        left: `${coords.left}px`,
        visibility: coords.ready ? "visible" : "hidden",
      }}
      className={`z-[9999] ${widthClassName} rounded-xl bg-[#0e1424]/98 backdrop-blur-md border border-emerald-500/45 shadow-[0_20px_50px_rgba(0,0,0,0.75)] ring-1 ring-white/5 p-2 text-xs ${className}`}
    >
      {children}
    </div>,
    document.body
  );
};
