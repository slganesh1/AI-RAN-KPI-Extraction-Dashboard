import React, { useState } from "react";
import { useNavigate } from "react-router-dom";
import { Wifi, Lock, User, AlertCircle } from "lucide-react";
import { login, getMe } from "../api/client";
import { useAuthStore } from "../store/auth";

export default function Login() {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const navigate = useNavigate();
  const setAuth = useAuthStore((s) => s.setAuth);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    setLoading(true);
    try {
      const tokenData = await login(username, password);
      localStorage.setItem("ran_token", tokenData.access_token);
      const me = await getMe();
      setAuth(tokenData.access_token, me);
      navigate("/");
    } catch {
      setError("Invalid username or password");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen bg-ran-bg flex items-center justify-center p-4">
      {/* Background grid */}
      <div
        className="absolute inset-0 opacity-5"
        style={{
          backgroundImage:
            "linear-gradient(#0ea5e9 1px, transparent 1px), linear-gradient(90deg, #0ea5e9 1px, transparent 1px)",
          backgroundSize: "40px 40px",
        }}
      />

      <div className="relative w-full max-w-md fade-in">
        {/* Logo */}
        <div className="text-center mb-8">
          <div className="inline-flex items-center justify-center w-16 h-16 rounded-2xl bg-ran-accent/20 border border-ran-accent/30 mb-4">
            <Wifi className="w-8 h-8 text-ran-accent" />
          </div>
          <h1 className="text-2xl font-bold text-white">AI-RAN Dashboard</h1>
          <p className="text-ran-muted text-sm mt-1">
            Multi-Vendor KPI Intelligence Platform
          </p>
        </div>

        {/* Card */}
        <div className="bg-ran-card border border-ran-border rounded-2xl p-8">
          <h2 className="text-lg font-semibold text-ran-text mb-6">Sign In</h2>

          <form onSubmit={handleSubmit} className="space-y-4">
            {/* Username */}
            <div>
              <label className="block text-sm text-ran-muted mb-1.5">Username</label>
              <div className="relative">
                <User className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-ran-muted" />
                <input
                  type="text"
                  value={username}
                  onChange={(e) => setUsername(e.target.value)}
                  className="w-full bg-ran-surface border border-ran-border rounded-lg pl-9 pr-4 py-2.5
                             text-ran-text placeholder-ran-muted text-sm
                             focus:outline-none focus:border-ran-accent transition-colors"
                  placeholder="admin"
                  required
                />
              </div>
            </div>

            {/* Password */}
            <div>
              <label className="block text-sm text-ran-muted mb-1.5">Password</label>
              <div className="relative">
                <Lock className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-ran-muted" />
                <input
                  type="password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  className="w-full bg-ran-surface border border-ran-border rounded-lg pl-9 pr-4 py-2.5
                             text-ran-text placeholder-ran-muted text-sm
                             focus:outline-none focus:border-ran-accent transition-colors"
                  placeholder="••••••••"
                  required
                />
              </div>
            </div>

            {/* Error */}
            {error && (
              <div className="flex items-center gap-2 text-ran-danger text-sm bg-ran-danger/10 border border-ran-danger/20 rounded-lg px-3 py-2">
                <AlertCircle className="w-4 h-4 flex-shrink-0" />
                {error}
              </div>
            )}

            {/* Submit */}
            <button
              type="submit"
              disabled={loading}
              className="w-full bg-ran-accent hover:bg-sky-400 disabled:opacity-50
                         text-white font-medium py-2.5 rounded-lg transition-colors text-sm"
            >
              {loading ? "Signing in..." : "Sign In"}
            </button>
          </form>

          {/* Demo credentials */}
          <div className="mt-6 pt-5 border-t border-ran-border">
            <p className="text-xs text-ran-muted mb-2">Demo credentials:</p>
            <div className="space-y-1 font-mono text-xs text-ran-muted">
              <div>admin / ranpassword123</div>
              <div>engineer / engineer123</div>
              <div>viewer / viewer123</div>
            </div>
          </div>
        </div>

        {/* Vendor logos */}
        <div className="flex items-center justify-center gap-6 mt-6 text-xs text-ran-muted">
          <span className="px-2 py-1 rounded border border-ran-border">Ericsson</span>
          <span className="px-2 py-1 rounded border border-ran-border">Nokia</span>
          <span className="px-2 py-1 rounded border border-ran-border">Huawei</span>
        </div>
      </div>
    </div>
  );
}
