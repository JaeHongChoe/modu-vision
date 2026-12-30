import { useState } from 'react';
import { Link } from 'react-router-dom';
import { LinkButton } from '../../components/Button';

export function AlertProjects({
  text,
  targets,
}: {
  text: string;
  targets: { name: string; to: string }[];
}) {
  const [expanded, setExpanded] = useState(false);
  return (
    <>
      <LinkButton aria-expanded={expanded} onClick={() => setExpanded(!expanded)}>
        {text}
      </LinkButton>
      {expanded &&
        targets.map((target) => (
          <span key={target.to} className="row">
            <Link className="link" to={target.to}>
              {target.name}
            </Link>
          </span>
        ))}
    </>
  );
}
