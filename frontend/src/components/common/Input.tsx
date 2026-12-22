import React, { useEffect, useId, useRef, useState } from 'react';

interface InputProps extends React.InputHTMLAttributes<HTMLInputElement> {
  label?: string;
  error?: string;
  fullWidth?: boolean;
}

const Input: React.FC<InputProps> = ({
  label,
  error,
  fullWidth = true,
  className = '',
  id: providedId,
  type,
  disabled,
  ...props
}) => {
  const generatedId = useId();
  const id = providedId || generatedId;
  const inputRef = useRef<HTMLInputElement>(null);
  const [passwordVisible, setPasswordVisible] = useState(false);
  const isPassword = type === 'password';

  useEffect(() => {
    if (!isPassword) return;
    const form = inputRef.current?.form;
    const hidePassword = () => setPasswordVisible(false);
    form?.addEventListener('reset', hidePassword);
    return () => form?.removeEventListener('reset', hidePassword);
  }, [isPassword]);

  const input = (
    <input id={id} ref={inputRef} type={isPassword && passwordVisible ? 'text' : type} disabled={disabled}
      className={`input w-full px-4 py-3 border rounded-lg focus:outline-none focus:ring-2 focus:ring-velo-green focus:border-transparent transition-all ${
        error ? 'border-red-500 focus:ring-red-500' : 'border-gray-300'
      } ${className}`}
      {...props}
    />
  );

  return (
    <div className={`${fullWidth ? 'w-full' : ''}`}>
      {label && (
        <label id={`${id}-label`} htmlFor={id} className="block text-sm font-semibold text-gray-700 mb-2">
          {label}
        </label>
      )}
      {isPassword ? <div className="password-field">
        {input}
        <button type="button" className="password-toggle" disabled={disabled} aria-controls={id}
          aria-label={passwordVisible ? 'Скрыть пароль' : 'Показать пароль'}
          aria-describedby={label ? `${id}-label` : undefined}
          onClick={() => setPasswordVisible(visible => !visible)}>
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor"
            strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            {passwordVisible ? (
              <path d="M10.7 5.1C11.1 5 11.6 5 12 5c4 0 7.5 2.5 10 7a16 16 0 0 1-3 3.8M6.2 6.9A16 16 0 0 0 2 12c2.5 4.5 6 7 10 7 1.6 0 3-.4 4.4-1.1M3 3l18 18" />
            ) : <>
              <path d="M2 12C4.5 7.5 8 5 12 5s7.5 2.5 10 7c-2.5 4.5-6 7-10 7S4.5 16.5 2 12Z" />
              <circle cx="12" cy="12" r="3" />
            </>}
          </svg>
        </button>
      </div> : input}
      {error && (
        <p className="mt-1 text-sm text-red-600">{error}</p>
      )}
    </div>
  );
};

export default Input;
