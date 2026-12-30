import { useEffect, useRef, useState, type FormEvent } from 'react';
import { getWebUrl, login } from '../src/lib/auth/session';
import { GIRIS_METNI } from '../src/lib/ui/copy';

export { getWebUrl };

export interface LoginFormProps {
  initialError?: string | null;
  onSuccess: () => void;
}

/** Render the OAuth2 password login form for the side panel. */
export function LoginForm({ initialError, onSuccess }: LoginFormProps) {
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(
    initialError ?? null,
  );
  const mountedRef = useRef(true);
  const submittingRef = useRef(false);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  useEffect(() => {
    setErrorMessage(initialError ?? null);
  }, [initialError]);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (submittingRef.current) return;

    submittingRef.current = true;
    setSubmitting(true);
    setErrorMessage(null);

    try {
      const result = await login(username.trim(), password);
      if (!mountedRef.current) return;

      if (result.ok) {
        setPassword('');
        onSuccess();
        return;
      }
      setErrorMessage(result.message);
    } finally {
      submittingRef.current = false;
      if (mountedRef.current) {
        setSubmitting(false);
      }
    }
  }

  return (
    <section className="kart giris-karti" aria-labelledby="giris-baslik">
      <h2 id="giris-baslik" className="alt-baslik">
        {GIRIS_METNI.baslik}
      </h2>
      <p className="ikincil-yazi">{GIRIS_METNI.aciklama}</p>

      <form className="giris-formu" onSubmit={(e) => void handleSubmit(e)}>
        <div className="alan-grubu">
          <label className="alan-etiketi" htmlFor="giris-kullanici">
            {GIRIS_METNI.kullaniciEtiketi}
          </label>
          <input
            id="giris-kullanici"
            className="alan-girdisi"
            type="text"
            autoComplete="username"
            required
            value={username}
            onChange={(e) => setUsername(e.target.value)}
            disabled={submitting}
          />
        </div>

        <div className="alan-grubu">
          <label className="alan-etiketi" htmlFor="giris-sifre">
            {GIRIS_METNI.sifreEtiketi}
          </label>
          <input
            id="giris-sifre"
            className="alan-girdisi"
            type="password"
            autoComplete="current-password"
            required
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            disabled={submitting}
          />
        </div>

        {errorMessage ? (
          <p className="form-hatasi" role="alert">
            {errorMessage}
          </p>
        ) : null}

        <button
          type="submit"
          className="birincil-dugme"
          disabled={submitting}
        >
          {submitting ? GIRIS_METNI.girisYapiliyor : GIRIS_METNI.girisYap}
        </button>
      </form>

      <p className="web-baglanti-satiri">
        <a
          className="web-baglanti"
          href={getWebUrl()}
          target="_blank"
          rel="noopener noreferrer"
        >
          {GIRIS_METNI.webdeAc}
        </a>
      </p>
    </section>
  );
}
