import { useEffect, useRef, useState, type SubmitEventHandler } from 'react';
import { Navigate, useNavigate, useSearchParams } from 'react-router';

import { openHref } from '@/app/navigation';
import { isSpaPath, safeNext } from '@/app/paths';
import { Logo } from '@/components/Logo';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { pageTitle } from '@/lib/format';

import { useLogin, useMe } from './api';

/**
 * Sign in.
 *
 * The only people who ever see this page are Shalamar staff, who already know what the system
 * does. It used to be half a green gradient with a strapline and the three coloured outcomes,
 * which read as a page selling the thing to someone who had not met it. What a hospital sign-in
 * needs is the name of the system, the form, and who to call when it will not let you in; the
 * three outcomes moved to the "?" help, where someone new would look for them.
 */
export function LoginPage() {
  const [params] = useSearchParams();
  const next = safeNext(params.get('next'));
  const navigate = useNavigate();
  const me = useMe();
  const login = useLogin();
  const [showPassword, setShowPassword] = useState(false);
  const password = useRef<HTMLInputElement>(null);

  useEffect(() => {
    document.title = pageTitle('Sign in');
  }, []);

  // Already signed in (a bookmarked sign-in page): straight on.
  if (me.data && !login.isSuccess) {
    return isSpaPath(next) ? <Navigate to={next} replace /> : <Redirect to={next} />;
  }

  const submit: SubmitEventHandler<HTMLFormElement> = (e) => {
    e.preventDefault();
    const form = new FormData(e.currentTarget);
    const text = (name: string) => {
      const v = form.get(name);
      return typeof v === 'string' ? v : '';
    };
    login.mutate(
      { username: text('username'), password: text('password') },
      {
        onSuccess: () => openHref(next, navigate, { replace: true }),
        onError: () => password.current?.select(),
      },
    );
  };

  return (
    <main className="grid min-h-screen place-items-center bg-background px-6 py-10">
      <form className="w-full max-w-[380px]" onSubmit={submit} autoComplete="on">
        <div className="mb-8 flex flex-col items-center gap-2 text-center">
          <Logo size={44} />
          <h1 className="text-xl font-semibold tracking-tight">Paediatric Triage</h1>
          <p className="text-muted-foreground text-sm">Shalamar Hospital</p>
        </div>

        <Label htmlFor="username" className="mb-1.5 font-semibold">
          Username
        </Label>
        {/* The only thing to do on this page, as the server's own sign-in page did. */}
        {/* eslint-disable-next-line jsx-a11y/no-autofocus */}
        <Input id="username" name="username" autoComplete="username" required autoFocus className="h-11" />

        <Label htmlFor="password" className="mt-4 mb-1.5 font-semibold">
          Password
        </Label>
        <div className="relative">
          <Input
            ref={password}
            id="password"
            name="password"
            type={showPassword ? 'text' : 'password'}
            autoComplete="current-password"
            required
            className="h-11 pr-16"
          />
          <Button
            type="button"
            variant="ghost"
            size="sm"
            className="text-muted-foreground absolute top-1/2 right-1.5 -translate-y-1/2"
            aria-label={showPassword ? 'Hide password' : 'Show password'}
            onClick={() => {
              setShowPassword((s) => !s);
              password.current?.focus();
            }}
          >
            {showPassword ? 'Hide' : 'Show'}
          </Button>
        </div>

        <Button type="submit" className="mt-6 h-11 w-full font-semibold" disabled={login.isPending}>
          {login.isPending ? 'Signing in…' : 'Sign in'}
        </Button>
        <div role="alert" className="mt-3.5 min-h-5 text-[13.5px]">
          {login.error && (
            <p className="bg-danger-bg text-destructive rounded-lg px-3 py-2">{login.error.message}</p>
          )}
        </div>
        <p className="text-muted-foreground mt-6 border-t pt-4 text-center text-[12.5px]">
          For hospital staff only. If you cannot sign in, ask an administrator to reset your password.
        </p>
      </form>
    </main>
  );
}

/** A full page load to one of the server's own pages (Triage Cases and the rest). */
function Redirect({ to }: { to: string }) {
  useEffect(() => window.location.replace(to), [to]);
  return null;
}
