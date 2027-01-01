import { Fragment } from "react";
import { fieldNames, listed, type Catalog, type Permissions } from "@/lib/model";

function Filled({ words, last }: { words: string[]; last?: string }) {
  return (
    <>
      {words.map((word, i) => (
        <Fragment key={word}>
          {i > 0 && (i === words.length - 1 ? ` ${last ?? "and"} ` : ", ")}
          <span className="filled">{word}</span>
        </Fragment>
      ))}
    </>
  );
}

/** The pact as one sentence: who may do what with which data, and why. */
export function Sentence({
  app,
  permissions,
  purpose,
  catalog,
  past,
}: {
  app: string;
  permissions: Permissions;
  purpose: string;
  catalog: Catalog | undefined;
  past?: boolean;
}) {
  const names = (action: string) =>
    Object.entries(permissions)
      .filter(([, permission]) => permission.actions.includes(action))
      .flatMap(([resource, permission]) => fieldNames(resource, permission, catalog));
  const [read, write] = [names("read"), names("write")];
  const why = purpose.charAt(0).toLowerCase() + purpose.slice(1).replace(/\.$/, "");
  return (
    <p className="text-[1.3rem] leading-relaxed tracking-tight">
      {past ? "You let" : "I let"} <span className="filled">{app}</span>{" "}
      {read.length > 0 && (
        <>
          see my <Filled words={read} />
        </>
      )}
      {read.length > 0 && write.length > 0 && ", and "}
      {write.length > 0 && (
        <>
          change my <Filled words={write} />
        </>
      )}
      {read.length + write.length === 0 && <span className="text-soft">see nothing yet</span>}, so that it can{" "}
      <span className="filled">{why}</span>.
    </p>
  );
}

export const spoken = (permissions: Permissions, catalog: Catalog | undefined) =>
  listed(Object.entries(permissions).flatMap(([r, p]) => fieldNames(r, p, catalog)));
