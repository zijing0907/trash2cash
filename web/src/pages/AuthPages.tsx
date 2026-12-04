import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";

import { Button, ButtonLink, ErrorNote } from "../components/ui";
import { api } from "../lib/api";
import { START } from "../lib/roles";
import type { User } from "../lib/types";

function useAfterAuth() {
  const qc = useQueryClient();
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const next = params.get("next");
  // Only follow local paths, never another site; without one, each role starts on its own screen
  const asked = next && next.startsWith("/") && !next.startsWith("//") ? next : null;
  return (user: User) => {
    qc.setQueryData(["me"], user);
    void qc.invalidateQueries({ queryKey: ["scans"] });
    navigate(asked ?? START[user.role], { replace: true });
  };
}

function Field(props: {
  label: string;
  type: string;
  name: string;
  autoComplete: string;
  value: string;
  onChange: (v: string) => void;
  hint?: string;
  minLength?: number;
}) {
  return (
    <label className="field">
      <span>{props.label}</span>
      <input
        required
        type={props.type}
        name={props.name}
        autoComplete={props.autoComplete}
        value={props.value}
        minLength={props.minLength}
        onChange={(e) => props.onChange(e.target.value)}
        className="input"
      />
      {props.hint && <small className="field__help">{props.hint}</small>}
    </label>
  );
}

function AuthLayout({ title, sub, children }: { title: string; sub: React.ReactNode; children: React.ReactNode }) {
  return (
    <div className="container auth">
      <div className="auth__intro">
        <h1>{title}</h1>
        <p className="lead">{sub}</p>
      </div>
      {children}
    </div>
  );
}

export function LoginPage() {
  const done = useAfterAuth();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const login = useMutation({ mutationFn: () => api.login(email, password), onSuccess: done });
  const [params] = useSearchParams();

  return (
    <AuthLayout
      title="Welcome back"
      sub={
        <>
          New here?{" "}
          <Link to={`/signup?${params}`} className="link">
            Create an account
          </Link>
        </>
      }
    >
      <form
        className="form"
        onSubmit={(e: FormEvent) => {
          e.preventDefault();
          login.mutate();
        }}
      >
        <Field label="E-mail" type="email" name="email" autoComplete="email" value={email} onChange={setEmail} />
        <Field
          label="Password"
          type="password"
          name="password"
          autoComplete="current-password"
          value={password}
          onChange={setPassword}
        />
        {login.error && <ErrorNote>{login.error.message}</ErrorNote>}
        <Button type="submit" busy={login.isPending}>
          Log in
        </Button>
        <Link to={email ? `/forgot?email=${encodeURIComponent(email)}` : "/forgot"} className="link small-print">
          Forgot your password?
        </Link>
      </form>
    </AuthLayout>
  );
}

export function SignupPage() {
  const done = useAfterAuth();
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const signup = useMutation({ mutationFn: () => api.register(email, password, name), onSuccess: done });
  const [params] = useSearchParams();

  return (
    <AuthLayout
      title="Join Trash2Cash"
      sub={
        <>
          Keep a history of your scans. Already have an account?{" "}
          <Link to={`/login?${params}`} className="link">
            Log in
          </Link>
        </>
      }
    >
      <form
        className="form"
        onSubmit={(e: FormEvent) => {
          e.preventDefault();
          signup.mutate();
        }}
      >
        <Field label="Your name" type="text" name="name" autoComplete="nickname" value={name} onChange={setName} />
        <Field label="E-mail" type="email" name="email" autoComplete="email" value={email} onChange={setEmail} />
        <Field
          label="Password"
          type="password"
          name="password"
          autoComplete="new-password"
          value={password}
          onChange={setPassword}
          minLength={8}
          hint="At least 8 characters."
        />
        {signup.error && <ErrorNote>{signup.error.message}</ErrorNote>}
        <Button type="submit" busy={signup.isPending}>
          Create account
        </Button>
      </form>
    </AuthLayout>
  );
}

/** Asks for a link to set a new password. Says the same whether or not the e-mail has an account. */
export function ForgotPage() {
  const [params] = useSearchParams();
  const [email, setEmail] = useState(params.get("email") ?? "");
  const ask = useMutation({ mutationFn: () => api.forgot(email) });

  return (
    <AuthLayout
      title="Forgot your password?"
      sub={
        <>
          We e-mail you a link to choose a new one. Remembered it?{" "}
          <Link to="/login" className="link">
            Log in
          </Link>
        </>
      }
    >
      {ask.isSuccess ? (
        <div className="form" role="status">
          <p className="notice notice--ok">{ask.data.message}</p>
          <p className="small-print muted">
            Nothing after a few minutes? Check your spam folder, or ask an admin at your drop-off point for a reset
            link.
          </p>
        </div>
      ) : (
        <form
          className="form"
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            ask.mutate();
          }}
        >
          <Field label="E-mail" type="email" name="email" autoComplete="email" value={email} onChange={setEmail} />
          {ask.error && <ErrorNote>{ask.error.message}</ErrorNote>}
          <Button type="submit" busy={ask.isPending}>
            Send me a link
          </Button>
        </form>
      )}
    </AuthLayout>
  );
}

/** Where the e-mailed (or admin-made) link lands: choose a new password, then carry on logged in. */
export function ResetPage() {
  const [params] = useSearchParams();
  const token = params.get("token") ?? "";
  const done = useAfterAuth();
  const [password, setPassword] = useState("");
  const check = useQuery({
    queryKey: ["reset", token],
    queryFn: () => api.checkReset(token),
    enabled: !!token,
    retry: false,
  });
  const save = useMutation({ mutationFn: () => api.resetPassword(token, password), onSuccess: done });

  if (!token || check.error) {
    return (
      <AuthLayout title="This link no longer works" sub="Links work once, and only for a while.">
        <div className="form">
          <ButtonLink to="/forgot">Ask for a new link</ButtonLink>
        </div>
      </AuthLayout>
    );
  }
  return (
    <AuthLayout
      title="Choose a new password"
      sub={
        check.data?.display_name
          ? `For ${check.data.display_name}. Other devices will be signed out.`
          : "Other devices will be signed out."
      }
    >
      <form
        className="form"
        onSubmit={(e: FormEvent) => {
          e.preventDefault();
          save.mutate();
        }}
      >
        <Field
          label="New password"
          type="password"
          name="password"
          autoComplete="new-password"
          value={password}
          onChange={setPassword}
          minLength={8}
          hint="At least 8 characters."
        />
        {save.error && <ErrorNote>{save.error.message}</ErrorNote>}
        <Button type="submit" busy={save.isPending} disabled={check.isPending}>
          Save and log in
        </Button>
      </form>
    </AuthLayout>
  );
}
