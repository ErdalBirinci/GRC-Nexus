import { Link } from "react-router-dom";

export function NotFoundPage() {
  return (
    <div className="not-found">
      <p className="eyebrow">404</p>
      <h1>Page not found</h1>
      <p className="page-lede">
        This address does not match a screen in the current build. Return to the overview to see the
        available foundation checks.
      </p>
      <Link className="btn btn-primary btn-md" to="/">
        Return to overview
      </Link>
    </div>
  );
}
