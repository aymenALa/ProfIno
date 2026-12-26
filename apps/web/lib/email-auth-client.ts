import { api } from "./api-client";

export type EmailAuthResult = {
  status: "signed_in" | "email_confirmation_required";
  email_confirmation_required: boolean;
  request_id: string;
};

export function signUpWithEmail(email: string, password: string, confirmationPassword: string): Promise<EmailAuthResult> {
  return api.post<EmailAuthResult>("/api/v1/auth/signup", { email, password, confirmation_password: confirmationPassword });
}

export function signInWithEmail(email: string, password: string): Promise<EmailAuthResult> {
  return api.post<EmailAuthResult>("/api/v1/auth/signin", { email, password });
}
