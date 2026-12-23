import { useRef, useState } from "react";
import { Link, Navigate, useLocation, useNavigate } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";
import { AuthLayout } from "../components/AuthLayout";
import { ErrorNote } from "../components/Bits";
import { PasswordInput } from "../components/PasswordInput";
import { errorMessage, fieldErrors } from "../lib/call";

export default function Login() {
  const { user, login, bootError } = useAuth();
  const nav = useNavigate();
  const loc = useLocation();
  const from = (loc.state as { from?: string } | null)?.from ?? "/";
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [fields, setFields] = useState<Record<string, string>>({});

  const emailBox = useRef<HTMLInputElement>(null);
  const passwordBox = useRef<HTMLInputElement>(null);

  if (user) return <Navigate to={from} replace />;

  /** Show the messages under their boxes and move to the first one that needs fixing. */
  function showFields(f: Record<string, string>) {
    setFields(f);
    (f.email ? emailBox : passwordBox).current?.focus();
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    const missing: Record<string, string> = {};
    if (!email.trim()) missing.email = "Enter your email.";
    if (!password) missing.password = "Enter your password.";
    if (Object.keys(missing).length) {
      setErr(null);
      showFields(missing);
      return;
    }
    setBusy(true);
    setErr(null);
    setFields({});
    try {
      await login({ email: email.trim(), password });
      nav(from, { replace: true });
    } catch (ex) {
      const f = fieldErrors(ex);
      if (Object.keys(f).length) showFields(f);
      else setErr(errorMessage(ex));
    } finally {
      setBusy(false);
    }
  }

  return (
    <AuthLayout
      title="Reach the apex of clinical thinking."
      intro="The apex is the tip of the heart and the top of the mountain. Train case by case until you think like a doctor."
    >
      <form className="auth-form" onSubmit={submit} noValidate>
        <h2 className="sr-only">Log in</h2>
        {bootError && <ErrorNote>{bootError}</ErrorNote>}
        {err && <ErrorNote>{err}</ErrorNote>}
        <div className="field">
          <label className="field-label" htmlFor="email">Email</label>
          <input ref={emailBox} id="email" className="input" type="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} required aria-invalid={!!fields.email} aria-describedby={fields.email ? "email-error" : undefined} />
          {fields.email && <p id="email-error" className="field-error">{fields.email}</p>}
        </div>
        <div className="field">
          <label className="field-label" htmlFor="password">Password</label>
          <PasswordInput ref={passwordBox} id="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} required aria-invalid={!!fields.password} aria-describedby={fields.password ? "password-error" : undefined} />
          {fields.password && <p id="password-error" className="field-error">{fields.password}</p>}
        </div>
        <button className="btn btn-primary btn-block" type="submit" disabled={busy}>{busy ? "Logging in" : "Log in"}</button>
        <p className="auth-switch">New here? <Link to="/register">Create an account</Link></p>
      </form>
    </AuthLayout>
  );
}
