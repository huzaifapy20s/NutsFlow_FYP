import { useState } from "react";
import { useDispatch, useSelector } from "react-redux";
import { Navigate } from "react-router-dom";
import { Eye, EyeOff, Headphones } from "lucide-react";
import { loginUser, setLoginField } from "../../features/auth/authSlice";
import logo from "../../../logo.png";

export default function LoginPage() {
  const dispatch = useDispatch();
  const { accessToken, loginForm, loading, error } = useSelector(state => state.auth);
  const [showPassword, setShowPassword] = useState(false);
  const [rememberMe, setRememberMe] = useState(true);
  if (accessToken) return <Navigate to="/" replace />;
  return <main className="login-workspace"><section className="login-card">
    <div className="login-brand"><img src={logo} alt="Nuts Flow" /><div><strong>Nuts Flow</strong><small>ERP & Point of Sale</small></div></div>
    <h1>Welcome back</h1><p className="mt-1 text-sm text-slate-500">Sign in to your business workspace.</p>
    <form onSubmit={event => { event.preventDefault(); dispatch(loginUser()); }}>
      <label htmlFor="login-email">Email address<input id="login-email" type="email" autoComplete="username" value={loginForm.email} onChange={event => dispatch(setLoginField({ field: "email", value: event.target.value }))} placeholder="Enter your email address" required /></label>
      <label htmlFor="login-password">Password<div className="login-password"><input id="login-password" type={showPassword ? "text" : "password"} autoComplete="current-password" value={loginForm.password} onChange={event => dispatch(setLoginField({ field: "password", value: event.target.value }))} placeholder="Enter your password" required /><button type="button" className="icon-button" aria-label={showPassword ? "Hide password" : "Show password"} onClick={() => setShowPassword(value => !value)}>{showPassword ? <EyeOff size={16} /> : <Eye size={16} />}</button></div></label>
      <label className="remember-row"><input type="checkbox" checked={rememberMe} onChange={() => setRememberMe(value => !value)} />Remember me</label>
      {error && <p role="alert" className="rounded-lg border border-rose-200 bg-rose-50 p-2 text-xs text-rose-700">{error}</p>}
      <button type="submit" className="primary-btn" disabled={loading}>{loading ? "Signing in..." : "Sign in"}</button>
    </form>
    <a href="https://wa.me/923293366565" target="_blank" rel="noopener noreferrer" className="login-support"><Headphones size={15} />Need help? Contact admin</a>
  </section></main>;
}
