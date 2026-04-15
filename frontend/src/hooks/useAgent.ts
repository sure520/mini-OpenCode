"use client";

import { useEffect, useState } from "react";
import { getStatus, type StatusResponse } from "@/lib/api";

/** Hook to track the backend agent status. */
export function useAgentStatus() {
  const [status, setStatus] = useState<StatusResponse | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    const check = async () => {
      const result = await getStatus();
      setStatus(result.data);
      setLoading(false);
    };
    check();
    const interval = setInterval(check, 10000);
    return () => clearInterval(interval);
  }, []);

  return { status, loading };
}
