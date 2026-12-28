import { useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import {
  Mail,
  Lock,
  Eye,
  EyeOff,
  Truck,
  MapPin,
  FileText,
  LoaderCircle,
  AlertCircle,
  Sun,
  Moon,
} from "lucide-react";

import {
  canRoleAccessPath,
  getDefaultRouteForRole,
  useAuth,
} from "../../context/useAuth";
import { useTheme } from "../../context/themeUtils";
import { extractApiErrors, validateEmailInput } from "../../utils/formatters";

const REMEMBERED_EMAIL_KEY = "swift_oms_remembered_email";

function extractLoginError(error) {
  const { message, fieldErrors } = extractApiErrors(
    error,
    "Unable to sign in. Please try again.",
  );
  const firstFieldMsg = Object.values(fieldErrors)[0];
  return firstFieldMsg ? String(firstFieldMsg) : message;
}

function Login() {
  const navigate = useNavigate();
  const location = useLocation();
  const { login } = useAuth();
  const { resolvedTheme, setTheme } = useTheme();

  const [email, setEmail] = useState(
    () => localStorage.getItem(REMEMBERED_EMAIL_KEY) || "",
  );
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [rememberMe, setRememberMe] = useState(() =>
    Boolean(localStorage.getItem(REMEMBERED_EMAIL_KEY)),
  );
  const [forgotNotice, setForgotNotice] = useState(false);

  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");
  const [fieldErrors, setFieldErrors] = useState({});

  const handleSubmit = async (event) => {
    event.preventDefault();
    if (submitting) return;

    const trimmedEmail = email.trim().toLowerCase();
    const nextFieldErrors = {};

    const emailError = validateEmailInput(trimmedEmail);
    if (emailError) {
      nextFieldErrors.email = emailError;
    }

    if (!password) {
      nextFieldErrors.password = "Password is required.";
    }

    if (Object.keys(nextFieldErrors).length > 0) {
      setFieldErrors(nextFieldErrors);
      return;
    }

    try {
      setSubmitting(true);
      setError("");
      setFieldErrors({});
      setForgotNotice(false);

      const authenticatedUser = await login(trimmedEmail, password);

      if (rememberMe) {
        localStorage.setItem(REMEMBERED_EMAIL_KEY, trimmedEmail);
      } else {
        localStorage.removeItem(REMEMBERED_EMAIL_KEY);
      }

      const requestedPath = location.state?.from?.pathname;
      const targetPath =
        requestedPath &&
        requestedPath !== "/login" &&
        canRoleAccessPath(authenticatedUser.role, requestedPath)
          ? requestedPath
          : getDefaultRouteForRole(authenticatedUser.role);

      navigate(targetPath, { replace: true });
    } catch (err) {
      setError(extractLoginError(err));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="min-h-screen w-full bg-white lg:grid lg:grid-cols-2">
      {/* LEFT BRAND HERO PANEL */}

      <aside className="relative hidden min-w-0 overflow-hidden bg-[#142440] text-white lg:flex lg:flex-col lg:justify-between">
        <img
          src="/login-hero.webp"
          alt=""
          aria-hidden="true"
          width={960}
          height={857}
          fetchPriority="high"
          decoding="async"
          className="pointer-events-none absolute inset-0 h-full w-full object-cover object-left-bottom"
        />

        {/* Subtle legibility gradient overlay matching reference */}
        <div
          aria-hidden="true"
          className="absolute inset-0 bg-gradient-to-r from-[#0F1B33]/65 via-[#142440]/20 to-transparent"
        />
        <div
          aria-hidden="true"
          className="absolute inset-x-0 bottom-0 h-44 bg-gradient-to-t from-[#0B1426]/85 via-[#0F1B33]/40 to-transparent"
        />

        {/* Headline + bottom features */}
        <div className="relative z-10 flex flex-1 flex-col justify-between px-10 pb-8 pt-24 xl:px-12 xl:pt-28">
          <div className="max-w-md space-y-3">
            <h2 className="text-4xl font-bold tracking-tight text-white">
              Swift Logistics
            </h2>
            <p className="text-2xl font-semibold text-white/95">
              Order Management System
            </p>
            <div className="pt-1">
              <div className="h-1 w-10 rounded-full bg-[#3144D3]" />
            </div>
            <p className="pt-2 text-base leading-relaxed text-slate-100/95">
              Manage orders, drivers, deliveries and
              <br />
              invoices in one place.
            </p>
          </div>

          <div className="grid grid-cols-3 divide-x divide-white/25 pt-6">
            <div className="flex items-center gap-3 pr-4">
              <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-white/10 text-white backdrop-blur-xs">
                <Truck size={20} />
              </div>
              <span className="text-xs font-medium leading-snug text-slate-100">
                Order
                <br />
                Management
              </span>
            </div>

            <div className="flex items-center gap-3 px-4">
              <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-white/10 text-white backdrop-blur-xs">
                <MapPin size={20} />
              </div>
              <span className="text-xs font-medium leading-snug text-slate-100">
                Live
                <br />
                Tracking
              </span>
            </div>

            <div className="flex items-center gap-3 pl-4">
              <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-white/10 text-white backdrop-blur-xs">
                <FileText size={20} />
              </div>
              <span className="text-xs font-medium leading-snug text-slate-100">
                Invoices &amp;
                <br />
                Payments
              </span>
            </div>
          </div>
        </div>
      </aside>

      {/* RIGHT SIGN-IN PANEL */}

      <main className="relative flex min-h-screen min-w-0 flex-col justify-center overflow-hidden bg-white px-6 py-10 sm:px-12">
        <button
          type="button"
          onClick={() => setTheme(resolvedTheme === "dark" ? "light" : "dark")}
          aria-label={`Switch to ${resolvedTheme === "dark" ? "light" : "dark"} mode`}
          title={`Switch to ${resolvedTheme === "dark" ? "light" : "dark"} mode`}
          className="absolute right-5 top-5 z-20 flex h-9 w-9 items-center justify-center rounded-lg border border-slate-200 bg-white text-slate-600 transition hover:bg-slate-50 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#3144D3]"
        >
          {resolvedTheme === "dark" ? <Sun size={17} /> : <Moon size={17} />}
        </button>

        {/* Soft bottom-right wave accent matching reference UI */}
        <svg
          aria-hidden="true"
          viewBox="0 0 600 180"
          preserveAspectRatio="none"
          className={`pointer-events-none absolute bottom-0 right-0 h-32 w-full ${
            resolvedTheme === "dark" ? "opacity-10" : "opacity-75"
          }`}
        >
          <path
            d="M0,180 C160,150 320,90 600,40 L600,180 Z"
            fill="#EEF2FF"
          />
          <path
            d="M120,180 C280,145 430,110 600,85 L600,180 Z"
            fill="#E0E7FF"
          />
        </svg>

        <div className="relative z-10 mx-auto w-full max-w-[400px]">
          {/* Brand Logo */}
          <div className="mb-8 flex flex-col items-center text-center sm:mb-10">
            <div className="flex items-center justify-center gap-2.5">
              <img
                src="/swift-logistics-mark.webp"
                alt="Swift Logistics"
                width={146}
                height={49}
                className="h-7 w-auto object-contain"
              />
              <span className="text-2xl font-extrabold italic tracking-tight text-[#111A33]">
                Swift Logistics
              </span>
            </div>
            <p className="mt-1.5 text-xs font-semibold uppercase tracking-widest text-slate-600 lg:hidden">
              Order Management System
            </p>
          </div>

          <div className="mb-7">
            <h1 className="text-3xl font-bold tracking-tight text-[#111A33]">
              Sign In
            </h1>
            <p className="mt-1.5 text-sm text-slate-500">
              Access your Swift Logistics account
            </p>
          </div>

          {error && (
            <div
              role="alert"
              className="mb-5 flex items-start gap-2.5 rounded-xl border border-red-200 bg-red-50 px-3.5 py-3 text-sm text-red-700"
            >
              <AlertCircle size={18} className="mt-0.5 shrink-0" />
              <span>{error}</span>
            </div>
          )}

          {forgotNotice && (
            <div
              role="status"
              className="mb-5 rounded-xl border border-blue-200 bg-blue-50 px-3.5 py-3 text-xs font-medium text-[#3144D3]"
            >
              Contact your Swift Logistics administrator to reset your account
              password.
            </div>
          )}

          <form onSubmit={handleSubmit} noValidate className="space-y-4">
            {/* Email Field */}
            <div>
              <label htmlFor="login-email" className="sr-only">
                Email address
              </label>

              <div className="relative">
                <Mail
                  size={18}
                  className="pointer-events-none absolute left-3.5 top-1/2 -translate-y-1/2 text-slate-400"
                />

                <input
                  id="login-email"
                  name="email"
                  type="email"
                  autoComplete="email"
                  value={email}
                  disabled={submitting}
                  onChange={(event) => {
                    setEmail(event.target.value);
                    setError("");
                    setFieldErrors((prev) => ({ ...prev, email: "" }));
                  }}
                  placeholder="Enter your email"
                  aria-invalid={Boolean(fieldErrors.email)}
                  className={`h-12 w-full rounded-xl border bg-white pl-11 pr-4 text-sm text-[#111A33] outline-none transition placeholder:text-slate-400 focus:ring-3 ${
                    fieldErrors.email
                      ? "border-red-500 focus:border-red-500 focus:ring-red-500/15"
                      : "border-slate-200 focus:border-[#3144D3] focus:ring-[#3144D3]/15"
                  }`}
                />
              </div>

              {fieldErrors.email && (
                <p role="alert" className="mt-1.5 text-xs text-red-600">
                  {fieldErrors.email}
                </p>
              )}
            </div>

            {/* Password Field */}
            <div>
              <label htmlFor="login-password" className="sr-only">
                Password
              </label>

              <div className="relative">
                <Lock
                  size={18}
                  className="pointer-events-none absolute left-3.5 top-1/2 -translate-y-1/2 text-slate-400"
                />

                <input
                  id="login-password"
                  name="password"
                  type={showPassword ? "text" : "password"}
                  autoComplete="current-password"
                  value={password}
                  disabled={submitting}
                  onChange={(event) => {
                    setPassword(event.target.value);
                    setError("");
                    setFieldErrors((prev) => ({ ...prev, password: "" }));
                  }}
                  placeholder="Enter your password"
                  aria-invalid={Boolean(fieldErrors.password)}
                  className={`h-12 w-full rounded-xl border bg-white pl-11 pr-11 text-sm text-[#111A33] outline-none transition placeholder:text-slate-400 focus:ring-3 ${
                    fieldErrors.password
                      ? "border-red-500 focus:border-red-500 focus:ring-red-500/15"
                      : "border-slate-200 focus:border-[#3144D3] focus:ring-[#3144D3]/15"
                  }`}
                />

                <button
                  type="button"
                  onClick={() => setShowPassword((prev) => !prev)}
                  aria-label={showPassword ? "Hide password" : "Show password"}
                  className="absolute right-3 top-1/2 -translate-y-1/2 rounded-md p-1 text-slate-400 transition hover:text-slate-600 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#3144D3]"
                >
                  {showPassword ? <EyeOff size={18} /> : <Eye size={18} />}
                </button>
              </div>

              {fieldErrors.password && (
                <p role="alert" className="mt-1.5 text-xs text-red-600">
                  {fieldErrors.password}
                </p>
              )}
            </div>

            {/* Remember me & Forgot password */}
            <div className="flex items-center justify-between pt-0.5 text-sm">
              <label className="inline-flex cursor-pointer items-center gap-2 text-slate-600">
                <input
                  type="checkbox"
                  checked={rememberMe}
                  onChange={(event) => setRememberMe(event.target.checked)}
                  className="h-4 w-4 rounded border-slate-300 accent-[#3144D3]"
                />
                <span>Remember me</span>
              </label>

              <button
                type="button"
                onClick={() => setForgotNotice((prev) => !prev)}
                className="rounded font-medium text-[#3144D3] transition hover:text-[#2637B8] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#3144D3]"
              >
                Forgot password?
              </button>
            </div>

            {/* Sign In Button */}
            <button
              type="submit"
              disabled={submitting}
              className="mt-2 flex h-12 w-full items-center justify-center gap-2 rounded-xl bg-[#3144D3] text-sm font-semibold text-white shadow-sm transition hover:bg-[#2637B8] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#3144D3] disabled:cursor-not-allowed disabled:opacity-65"
            >
              {submitting && (
                <LoaderCircle size={18} className="animate-spin" />
              )}
              {submitting ? "Signing In..." : "Sign In"}
            </button>
          </form>
        </div>
      </main>
    </div>
  );
}

export default Login;
