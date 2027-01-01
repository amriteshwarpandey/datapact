import type { Metadata } from "next";
import { Seal } from "@/components/shell";
import { SignIn } from "@/components/sign-in";

export const metadata: Metadata = { title: "Sign in" };

export default function LoginPage() {
  return (
    <main className="mx-auto grid min-h-dvh max-w-5xl items-center gap-12 px-5 py-12 md:grid-cols-[1.25fr_1fr]">
      <div>
        <p className="flex items-center gap-2 text-2xl font-bold tracking-tight">
          <Seal /> DataPact
        </p>
        <h1 className="mt-8 max-w-[13ch] !text-5xl sm:!text-6xl">Your data, on your terms</h1>
        <div className="slip relative mt-10 max-w-md rotate-[-1.5deg] p-6">
          <p className="text-xl leading-relaxed tracking-tight">
            I let <span className="filled">QuickDrop</span> see my <span className="filled">name</span> and{" "}
            <span className="filled">city</span>, so that it can <span className="filled">deliver my orders</span>.
          </p>
          <span className="absolute -bottom-7 right-6">
            <Seal size={64} />
          </span>
        </div>
        <p className="mt-12 max-w-[46ch] text-lg text-soft">
          Every app asks here first. You choose the details it gets, you see each time it looks, and you can end the
          pact at any moment.
        </p>
      </div>
      <div className="slip p-7">
        <SignIn
          demo={[
            { email: "rahul@example.com", label: "Rahul" },
            { email: "developer@example.com", label: "Developer" },
            { email: "admin@example.com", label: "Administrator" },
            { email: "auditor@example.com", label: "Auditor" },
          ]}
        />
      </div>
    </main>
  );
}
