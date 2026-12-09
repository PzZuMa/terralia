/**
 * Compresión de fotos en el navegador, portada del legacy: máximo 1280 px de
 * lado, JPEG con calidad 0,82 y hasta 400 KB por foto (bajando la calidad si
 * hace falta). Así el ítem que viaja al servidor cabe en el tope de 3 MB.
 */

export const MAX_FOTOS = 3;
export const MAX_LADO = 1280;
export const CALIDAD = 0.82;
export const MAX_KB = 400;

export interface FotoComprimida {
  nombre: string;
  datos: string;
  kb: number;
}

export function comprimirFoto(archivo: File): Promise<FotoComprimida> {
  return new Promise((resolver, rechazar) => {
    const lector = new FileReader();
    lector.onerror = () => rechazar(new Error("no se pudo leer la foto"));
    lector.onload = () => {
      const imagen = new Image();
      imagen.onerror = () => rechazar(new Error("imagen ilegible"));
      imagen.onload = () => {
        try {
          const escala = Math.min(
            1,
            MAX_LADO / Math.max(imagen.width, imagen.height),
          );
          const lienzo = document.createElement("canvas");
          lienzo.width = Math.max(1, Math.round(imagen.width * escala));
          lienzo.height = Math.max(1, Math.round(imagen.height * escala));
          const contexto = lienzo.getContext("2d");
          if (!contexto) {
            rechazar(new Error("no se pudo comprimir la foto"));
            return;
          }
          contexto.drawImage(imagen, 0, 0, lienzo.width, lienzo.height);

          let datos = lienzo.toDataURL("image/jpeg", CALIDAD);
          let calidad = CALIDAD;
          while (datos.length / 1024 > MAX_KB && calidad > 0.4) {
            calidad -= 0.12;
            datos = lienzo.toDataURL("image/jpeg", calidad);
          }
          if (datos.length / 1024 > MAX_KB) {
            rechazar(new Error(`la foto no baja de ${MAX_KB} KB`));
            return;
          }
          resolver({
            nombre: archivo.name,
            datos,
            kb: Math.round(datos.length / 1024),
          });
        } catch (error) {
          rechazar(error instanceof Error ? error : new Error(String(error)));
        }
      };
      imagen.src = String(lector.result);
    };
    lector.readAsDataURL(archivo);
  });
}
