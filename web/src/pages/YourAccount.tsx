import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Download, KeyRound, Trash2 } from "lucide-react";
import { type FormEvent, useState } from "react";
import { useNavigate } from "react-router";

import { Button, ErrorNote } from "../components/ui";
import { api, myDataUrl } from "../lib/api";
import { useToast } from "../lib/toast";

/** The account itself (Phase 9a): a new password, a copy of everything stored, and leaving. */
export function YourAccount() {
  return (
    <section className="account__section" aria-labelledby="yours-head">
      <h2 id="yours-head">Your account and data</h2>
      <div className="yours">
        <NewPassword />
        <div className="yours__block">
          <h3>Download your data</h3>
          <p className="small-print muted">
            Everything Trash2Cash keeps about you: scans, the photos you donated, what was weighed for you, your points,
            vouchers, reports and home pickups. A zip of spreadsheets you can open anywhere.
          </p>
          <a className="btn btn--secondary btn--small" href={myDataUrl} download>
            <Download size={16} aria-hidden /> Download my data
          </a>
        </div>
        <DeleteAccount />
      </div>
    </section>
  );
}

function NewPassword() {
  const toast = useToast();
  const [open, setOpen] = useState(false);
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const save = useMutation({
    mutationFn: () => api.changePassword(current, next),
    onSuccess: () => {
      setOpen(false);
      setCurrent("");
      setNext("");
      toast("Password changed. Other devices are signed out.");
    },
  });
  return (
    <div className="yours__block">
      <h3>Password</h3>
      {open ? (
        <form
          className="form"
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            save.mutate();
          }}
        >
          <label className="field">
            <span>Current password</span>
            <input
              className="input"
              type="password"
              autoComplete="current-password"
              required
              value={current}
              onChange={(e) => setCurrent(e.target.value)}
            />
          </label>
          <label className="field">
            <span>New password</span>
            <input
              className="input"
              type="password"
              autoComplete="new-password"
              required
              minLength={8}
              value={next}
              onChange={(e) => setNext(e.target.value)}
            />
            <small className="field__help">At least 8 characters. Other devices will be signed out.</small>
          </label>
          {save.error && <ErrorNote>{save.error.message}</ErrorNote>}
          <div className="bintask__actions">
            <Button small type="submit" busy={save.isPending}>
              Save
            </Button>
            <Button small variant="quiet" onClick={() => setOpen(false)}>
              Cancel
            </Button>
          </div>
        </form>
      ) : (
        <Button small variant="secondary" onClick={() => setOpen(true)}>
          <KeyRound size={16} aria-hidden /> Change password
        </Button>
      )}
    </div>
  );
}

function DeleteAccount() {
  const qc = useQueryClient();
  const navigate = useNavigate();
  const toast = useToast();
  const [open, setOpen] = useState(false);
  const [password, setPassword] = useState("");
  const del = useMutation({
    mutationFn: () => api.deleteAccount(password),
    onSuccess: () => {
      qc.setQueryData(["me"], null);
      qc.removeQueries({ predicate: (q) => q.queryKey[0] !== "me" });
      navigate("/", { replace: true });
      toast("Your account is deleted. Thank you for recycling with Trash2Cash.", { ms: 8000 });
    },
  });
  return (
    <div className="yours__block">
      <h3>Delete your account</h3>
      {open ? (
        <form
          className="form yours__danger"
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            del.mutate();
          }}
        >
          <p className="small-print">This cannot be undone. When you delete your account:</p>
          <ul className="small-print">
            <li>the photos you donated or sent are deleted;</li>
            <li>your points and any vouchers you have not collected are gone;</li>
            <li>open home pickups are cancelled and your address is removed;</li>
            <li>
              what was already weighed stays in the totals, under “Deleted account”, so the bins’ fill still adds up.
            </li>
          </ul>
          <label className="field">
            <span>Your password, to confirm</span>
            <input
              className="input"
              type="password"
              autoComplete="current-password"
              required
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
          </label>
          {del.error && <ErrorNote>{del.error.message}</ErrorNote>}
          <div className="bintask__actions">
            <Button small type="submit" busy={del.isPending}>
              <Trash2 size={16} aria-hidden /> Delete my account
            </Button>
            <Button small variant="quiet" onClick={() => setOpen(false)}>
              Keep it
            </Button>
          </div>
        </form>
      ) : (
        <>
          <p className="small-print muted">You can download your data first.</p>
          <Button small variant="secondary" onClick={() => setOpen(true)}>
            <Trash2 size={16} aria-hidden /> Delete my account…
          </Button>
        </>
      )}
    </div>
  );
}
