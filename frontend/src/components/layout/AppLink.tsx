import type { AnchorHTMLAttributes } from 'react';
import { Link } from 'react-router';

import { isSpaPath } from '@/app/paths';

type Props = AnchorHTMLAttributes<HTMLAnchorElement> & { href: string };

/** A link that routes within this app, or loads one of the server's own pages. */
export function AppLink({ href, children, ...props }: Props) {
  return isSpaPath(href) ? (
    <Link to={href} {...props}>
      {children}
    </Link>
  ) : (
    <a href={href} {...props}>
      {children}
    </a>
  );
}
