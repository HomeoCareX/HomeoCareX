import { useEffect, useState } from "react";

function initials(name?: string) {
  if (!name) return "?";
  const parts = name.trim().split(/\s+/).filter((p) => !/^dr\.?$/i.test(p));
  return parts.slice(0, 2).map((p) => p[0]).join("").toUpperCase();
}

/** Shows the user's uploaded photo if one loads; falls back to initials otherwise. */
export function UserAvatar({
  userId, name, size = 36, version, className = "",
}: {
  userId?: string; name?: string; size?: number; version?: string | number; className?: string;
}) {
  const [broken, setBroken] = useState(false);
  useEffect(() => setBroken(false), [userId, version]);

  const style = { width: size, height: size, fontSize: Math.max(11, size * 0.36) };

  if (userId && !broken) {
    return (
      <img
        className={`user-avatar-img ${className}`}
        style={style}
        src={`/v1/users/${userId}/photo${version ? `?v=${version}` : ""}`}
        alt={name ?? "User"}
        onError={() => setBroken(true)}
      />
    );
  }
  return (
    <span className={`sidebar-avatar ${className}`} style={style}>
      {initials(name)}
    </span>
  );
}
