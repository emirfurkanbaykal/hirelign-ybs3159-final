import { Component, type ErrorInfo, type ReactNode } from 'react';
import { HATA_MESAJI } from '../src/lib/ui/copy';
import { ErrorView } from './ErrorView';

export interface HataSiniriProps {
  children: ReactNode;
}

interface HataSiniriState {
  hasError: boolean;
}

/** Prevent uncaught React render errors from escaping the side panel tree. */
export class HataSiniri extends Component<HataSiniriProps, HataSiniriState> {
  state: HataSiniriState = {
    hasError: false,
  };

  static getDerivedStateFromError(): HataSiniriState {
    return { hasError: true };
  }

  componentDidCatch(_error: Error, _info: ErrorInfo): void {
    // Error details stay contained inside the panel boundary.
  }

  render(): ReactNode {
    if (this.state.hasError) {
      return <ErrorView message={HATA_MESAJI.unknown_error} />;
    }

    return this.props.children;
  }
}
