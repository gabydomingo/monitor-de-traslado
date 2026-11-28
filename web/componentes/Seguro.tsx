"use client";

import { Component, type ReactNode } from "react";

// si una parte de la pagina se rompe (por ejemplo, llega un json con otra forma porque la
// pestana quedo abierta desde antes de un deploy), se cae solo esa parte y no toda la pagina
export class Seguro extends Component<{ children: ReactNode }, { roto: boolean }> {
  state = { roto: false };

  static getDerivedStateFromError() {
    return { roto: true };
  }

  render() {
    if (!this.state.roto) return this.props.children;
    return (
      <div className="mx-auto max-w-[1200px] px-4 py-8 md:px-8">
        <p className="border border-dashed border-filete px-4 py-6 text-[0.9375rem] text-tinta-2">
          Esta parte de la página no se pudo mostrar. Recargá la página para ver los datos
          actualizados.
        </p>
      </div>
    );
  }
}
