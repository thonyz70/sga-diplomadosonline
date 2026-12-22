from __future__ import annotations

from abc import ABC, abstractmethod
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
import re
import sys
import unittest

_CEDULA_RE = re.compile(r"^([VE])-?(\d{3,12})$")
_CORREO_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def normalizar_cedula(valor: str) -> str:
    limpia = valor.strip().upper().replace(" ", "")
    match = _CEDULA_RE.fullmatch(limpia)
    if not match:
        raise DomainError(
            "La cédula debe indicar nacionalidad con 'V' (venezolano) o 'E' "
            "(extranjero) seguida de dígitos, ej.: V-101 o E-87654321."
        )
    prefijo, numero = match.groups()
    return f"{prefijo}-{numero}"


def validar_correo(correo: str) -> str:
    limpio = correo.strip()
    if "@" not in limpio or not _CORREO_RE.fullmatch(limpio):
        raise DomainError("El correo electrónico debe incluir '@' y un dominio válido.")
    return limpio


class DomainError(ValueError):
    """Error de regla de negocio en el dominio SGA-DO."""


@dataclass
class Persona:
    cedula: str
    nombre: str
    correo: str

    def __post_init__(self) -> None:
        self.cedula = normalizar_cedula(self.cedula)
        self.nombre = self.nombre.strip()
        self.correo = validar_correo(self.correo)
        if not self.nombre:
            raise DomainError("El nombre es obligatorio.")


class ProgramaAcademico(ABC):
    MAX_NOTAS: int = 3

    def __init__(self, codigo: str = "", nombre: str = "") -> None:
        self.codigo = codigo.strip()
        self.nombre = nombre.strip()

    @property
    def tipo(self) -> str:
        return self.__class__.__name__

    @abstractmethod
    def calcular_aprobacion(self, notas: list[float]) -> bool:
        """Evalúa si un conjunto de notas aprueba el programa."""

    def calcular_promedio(self, notas: list[float]) -> float:
        if not notas:
            return 0.0
        return sum(notas) / len(notas)


class Curso(ProgramaAcademico):
    def calcular_aprobacion(self, notas: list[float]) -> bool:
        if len(notas) != self.MAX_NOTAS:
            return False
        # Alineado con Anexo QA (V-101: 10, 10, 10 -> APROBADO).
        return self.calcular_promedio(notas) >= 10.0


class Diplomado(ProgramaAcademico):
    def calcular_aprobacion(self, notas: list[float]) -> bool:
        if len(notas) != self.MAX_NOTAS:
            return False
        return self.calcular_promedio(notas) >= 14.0


class Bootcamp(ProgramaAcademico):
    def calcular_aprobacion(self, notas: list[float]) -> bool:
        if len(notas) != self.MAX_NOTAS:
            return False
        if any(nota < 14.0 for nota in notas):
            return False
        return self.calcular_promedio(notas) >= 14.0


MAPA_PROGRAMAS: dict[str, type[ProgramaAcademico]] = {
    "1": Curso,
    "2": Diplomado,
    "3": Bootcamp,
}


@dataclass
class Alumno(Persona):
    programa: ProgramaAcademico | None = None
    _notas: list[float] = field(
        default_factory=lambda: [0.0] * ProgramaAcademico.MAX_NOTAS,
        repr=False,
    )
    _notas_reales_cargadas: int = field(default=0, repr=False)
    _historial_notas: list[tuple[int, float, int]] = field(default_factory=list, repr=False)

    @property
    def notas(self) -> list[float]:
        return list(self._notas)

    @property
    def tiene_notas_reales(self) -> bool:
        return self._notas_reales_cargadas > 0

    @property
    def evaluacion_completa(self) -> bool:
        return self._notas_reales_cargadas >= ProgramaAcademico.MAX_NOTAS

    def matricular(self, programa: ProgramaAcademico) -> None:
        self.programa = programa

    def modificar_nota(self, numero_nota: int, nota: float) -> float:
        """Modifica la nota indicada (1 a 3) y guarda el estado anterior en la pila LIFO."""
        if not (1 <= numero_nota <= ProgramaAcademico.MAX_NOTAS):
            raise DomainError("El número de nota debe ser 1, 2 o 3.")
        if not (0.0 <= nota <= 20.0):
            raise DomainError("La nota debe estar entre 0 y 20.")
        idx = numero_nota - 1
        anterior = self._notas[idx]
        cargadas_antes = self._notas_reales_cargadas
        self._notas[idx] = float(nota)
        if self._notas_reales_cargadas < ProgramaAcademico.MAX_NOTAS:
            self._notas_reales_cargadas += 1
        self._historial_notas.append((idx, anterior, cargadas_antes))
        return anterior

    def agregar_nota(self, nota: float) -> None:
        siguiente_slot = min(self._notas_reales_cargadas + 1, ProgramaAcademico.MAX_NOTAS)
        if self._notas_reales_cargadas >= ProgramaAcademico.MAX_NOTAS:
            raise DomainError("El alumno ya tiene las 3 notas reales registradas.")
        self.modificar_nota(siguiente_slot, nota)

    def deshacer_ultima_nota(self) -> float:
        if not self._historial_notas:
            raise DomainError("No hay notas registradas para deshacer.")
        idx, anterior, cargadas_antes = self._historial_notas.pop()
        eliminada = self._notas[idx]
        self._notas[idx] = anterior
        self._notas_reales_cargadas = cargadas_antes
        return eliminada

    def promedio(self) -> float:
        if not self._notas:
            return 0.0
        return sum(self._notas) / len(self._notas)

    def estado_academico(self) -> str:
        if self.programa is None:
            return "SIN PROGRAMA"
        if not self.tiene_notas_reales:
            return "PENDIENTE"
        if not self.evaluacion_completa:
            return "PENDIENTE"
        return "APROBADO" if self.programa.calcular_aprobacion(self._notas) else "REPROBADO"

    def esta_aprobado(self) -> bool:
        if self.programa is None:
            raise DomainError("El alumno no tiene un programa académico asignado.")
        if not self.evaluacion_completa:
            return False
        return self.programa.calcular_aprobacion(self._notas)


@dataclass
class Profesor(Persona):
    especialidad: str = ""
    materia_asignada: str = ""


class SGA_DiplomadosOnline:
    """Agrega exclusivamente alumnos y profesores del sistema."""

    def __init__(self, directorio_datos: str | Path = ".") -> None:
        self._alumnos: dict[str, Alumno] = {}
        self._profesores: dict[str, Profesor] = {}
        self.directorio_datos = Path(directorio_datos)
        self.ruta_alumnos = self.directorio_datos / "alumnos.txt"
        self.ruta_profesores = self.directorio_datos / "profesores.txt"
        self.ruta_certificados = self.directorio_datos / "certificados_pendientes.txt"

    @property
    def alumnos(self) -> list[Alumno]:
        return list(self._alumnos.values())

    @property
    def profesores(self) -> list[Profesor]:
        return list(self._profesores.values())

    def validar_cedula_disponible(self, cedula: str, rol_destino: str) -> str:
        cedula_norm = normalizar_cedula(cedula)
        if cedula_norm in self._alumnos:
            raise DomainError(
                f"La cédula {cedula_norm} ya está registrada como alumno; "
                f"no puede registrarse como {rol_destino}."
            )
        if cedula_norm in self._profesores:
            raise DomainError(
                f"La cédula {cedula_norm} ya está registrada como profesor; "
                f"no puede registrarse como {rol_destino}."
            )
        return cedula_norm

    def registrar_alumno(self, alumno: Alumno) -> None:
        self.validar_cedula_disponible(alumno.cedula, "alumno")
        self._alumnos[alumno.cedula] = alumno

    def registrar_profesor(self, profesor: Profesor) -> None:
        self.validar_cedula_disponible(profesor.cedula, "profesor")
        self._profesores[profesor.cedula] = profesor

    def obtener_alumno(self, cedula: str) -> Alumno:
        cedula_norm = normalizar_cedula(cedula)
        alumno = self._alumnos.get(cedula_norm)
        if alumno is None:
            raise DomainError(f"Alumno con cédula {cedula_norm} no encontrado.")
        return alumno

    def asignar_programa_alumno(self, cedula: str, programa: ProgramaAcademico) -> None:
        self.obtener_alumno(cedula).matricular(programa)

    def registrar_nota_alumno(self, cedula: str, nota: float) -> None:
        self.obtener_alumno(cedula).agregar_nota(nota)

    def modificar_nota_alumno(self, cedula: str, numero_nota: int, nota: float) -> float:
        return self.obtener_alumno(cedula).modificar_nota(numero_nota, nota)

    def deshacer_nota_alumno(self, cedula: str) -> float:
        return self.obtener_alumno(cedula).deshacer_ultima_nota()

    def evaluar_alumno(self, cedula: str) -> bool:
        return self.obtener_alumno(cedula).esta_aprobado()

    def generar_cola_certificados(self) -> deque[Alumno]:
        cola: deque[Alumno] = deque()
        for alumno in self._alumnos.values():
            if alumno.programa is not None and alumno.esta_aprobado():
                cola.append(alumno)
        return cola

    def exportar_certificados_pendientes(self) -> deque[Alumno]:
        cola = self.generar_cola_certificados()
        lineas = [
            f"{a.cedula}|{a.nombre}|{a.correo}|{a.programa.tipo}|{a.promedio():.2f}"
            for a in cola
            if a.programa is not None
        ]
        self.ruta_certificados.write_text(
            "\n".join(lineas) + ("\n" if lineas else ""), encoding="utf-8"
        )
        return cola

    def guardar_alumnos_txt(self) -> None:
        lineas: list[str] = []
        for a in self._alumnos.values():
            prog_tipo = a.programa.tipo if a.programa else ""
            notas_str = ",".join(f"{n:.2f}" for n in a.notas)
            estado = a.estado_academico()
            promedio_txt = "0.00" if estado == "PENDIENTE" else f"{a.promedio():.2f}"
            lineas.append(
                f"{a.cedula}|{a.nombre}|{a.correo}|{prog_tipo}|{notas_str}|{promedio_txt}|{estado}"
            )
        self.ruta_alumnos.write_text(
            "\n".join(lineas) + ("\n" if lineas else ""), encoding="utf-8"
        )

    def guardar_profesores_txt(self) -> None:
        lineas = [
            f"{p.cedula}|{p.nombre}|{p.correo}|{p.especialidad}|{p.materia_asignada}"
            for p in self._profesores.values()
        ]
        self.ruta_profesores.write_text(
            "\n".join(lineas) + ("\n" if lineas else ""), encoding="utf-8"
        )

    def guardar_estado(self) -> None:
        self.guardar_alumnos_txt()
        self.guardar_profesores_txt()

    def cargar_estado(self) -> None:
        if self.ruta_profesores.exists():
            self._profesores.clear()
            for linea in self.ruta_profesores.read_text(encoding="utf-8").splitlines():
                if not linea.strip() or linea.lstrip().startswith("#"):
                    continue
                partes = [p.strip() for p in linea.split("|")]
                if len(partes) >= 5:
                    prof = Profesor(partes[0], partes[1], partes[2], partes[3], partes[4])
                    self.registrar_profesor(prof)

        if self.ruta_alumnos.exists():
            self._alumnos.clear()
            clases_prog: dict[str, type[ProgramaAcademico]] = {
                "Curso": Curso,
                "Diplomado": Diplomado,
                "Bootcamp": Bootcamp,
            }
            for linea in self.ruta_alumnos.read_text(encoding="utf-8").splitlines():
                if not linea.strip() or linea.lstrip().startswith("#"):
                    continue
                partes = [p.strip() for p in linea.split("|")]
                cedula, nombre, correo = partes[0], partes[1], partes[2]
                prog_tipo = partes[3] if len(partes) > 3 else ""
                notas_raw = partes[4] if len(partes) > 4 else ""
                col6 = partes[5] if len(partes) > 5 else ""
                estado_raw = partes[6].upper() if len(partes) > 6 else ""

                programa = clases_prog[prog_tipo]() if prog_tipo in clases_prog else None
                notas_cargadas = [0.0] * ProgramaAcademico.MAX_NOTAS
                if notas_raw:
                    vals = [
                        float(n) for n in notas_raw.split(",") if n.strip()
                    ][: ProgramaAcademico.MAX_NOTAS]
                    for i, val in enumerate(vals):
                        if not (0.0 <= val <= 20.0):
                            raise DomainError("La nota debe estar entre 0 y 20.")
                        notas_cargadas[i] = val

                # Compatibilidad: si col6 es entero 0..3 se usa como conteo;
                # si es promedio (ej. 10.00) o hay estado explícito, se infiere.
                if estado_raw == "PENDIENTE":
                    reales_cnt = 0
                elif estado_raw in ("APROBADO", "REPROBADO"):
                    reales_cnt = ProgramaAcademico.MAX_NOTAS
                elif col6.isdigit() and int(col6) <= ProgramaAcademico.MAX_NOTAS:
                    reales_cnt = int(col6)
                else:
                    reales_cnt = sum(1 for n in notas_cargadas if n > 0.0)

                alumno = Alumno(
                    cedula=cedula,
                    nombre=nombre,
                    correo=correo,
                    programa=programa,
                    _notas=notas_cargadas,
                    _notas_reales_cargadas=reales_cnt,
                )
                self.registrar_alumno(alumno)

    def mostrar_reporte(self) -> None:
        print("\n=== REPORTE GENERAL SGA-DO ===")
        print(f"Profesores activos ({len(self._profesores)}):")
        for p in self._profesores.values():
            print(
                f"  - [{p.cedula}] {p.nombre} | {p.correo} | {p.especialidad} | {p.materia_asignada}"
            )

        print(f"\nAlumnos registrados ({len(self._alumnos)}):")
        for a in self._alumnos.values():
            prog_txt = a.programa.tipo if a.programa else "N/A"
            if not a.tiene_notas_reales:
                resumen_notas = "PENDIENTE"
            else:
                resumen_notas = f"Promedio: {a.promedio():.2f} | {a.estado_academico()}"
            print(
                f"  - [{a.cedula}] {a.nombre} | {prog_txt} "
                f"| Notas: {a.notas} | {resumen_notas}"
            )

    def ejecutar_menu(self) -> None:
        self.cargar_estado()
        while True:
            print(
                "\n--- MENÚ SGA-DO ---\n"
                "1. Registrar Alumno\n"
                "2. Registrar Profesor\n"
                "3. Registrar Notas a un Alumno\n"
                "4. Deshacer Último Registro de Nota\n"
                "5. Generar Cola de Certificados\n"
                "6. Mostrar Reporte General\n"
                "7. Salir"
            )
            opcion = input("Seleccione una opción: ").strip()
            try:
                if opcion == "1":
                    self._cli_registrar_alumno()
                elif opcion == "2":
                    self._cli_registrar_profesor()
                elif opcion == "3":
                    self._cli_registrar_nota()
                elif opcion == "4":
                    self._cli_deshacer_nota()
                elif opcion == "5":
                    self._cli_cola_certificados()
                elif opcion == "6":
                    self.mostrar_reporte()
                elif opcion == "7":
                    self.guardar_estado()
                    self._alumnos.clear()
                    self._profesores.clear()
                    print("Cambios guardados y memoria limpia. Saliendo...")
                    break
                else:
                    print("Opción inválida.")
            except (DomainError, ValueError) as exc:
                print(f"Error: {exc}")

    @staticmethod
    def _solicitar_cedula(rol: str) -> str:
        while True:
            nacionalidad = (
                input(f"Nacionalidad del {rol} (V=Venezolano, E=Extranjero): ")
                .strip()
                .upper()
            )
            if nacionalidad not in ("V", "E"):
                print("Error: debes indicar 'V' o 'E'.")
                continue
            numero = input(f"Número de cédula del {rol}: ").strip()
            return normalizar_cedula(f"{nacionalidad}-{numero}")

    @staticmethod
    def _solicitar_correo() -> str:
        while True:
            correo = input("Correo: ").strip()
            try:
                return validar_correo(correo)
            except DomainError as exc:
                print(f"Error: {exc}")

    def _cli_registrar_alumno(self) -> None:
        cedula = self._solicitar_cedula("alumno")
        self.validar_cedula_disponible(cedula, "alumno")
        nombre = input("Nombre: ")
        correo = self._solicitar_correo()
        tipo = input("Tipo de programa (1=Curso, 2=Diplomado, 3=Bootcamp): ").strip()
        clase_prog = MAPA_PROGRAMAS.get(tipo)
        if clase_prog is None:
            raise DomainError("Tipo de programa inválido. Usa 1, 2 o 3.")
        alumno = Alumno(cedula=cedula, nombre=nombre, correo=correo, programa=clase_prog())
        self.registrar_alumno(alumno)
        self.guardar_alumnos_txt()
        print("Alumno registrado (3 notas en 0.0, estado PENDIENTE) y guardado en alumnos.txt.")

    def _cli_registrar_profesor(self) -> None:
        cedula = self._solicitar_cedula("profesor")
        self.validar_cedula_disponible(cedula, "profesor")
        nombre = input("Nombre: ")
        correo = self._solicitar_correo()
        especialidad = input("Especialidad: ")
        materia = input("Materia asignada: ")
        self.registrar_profesor(Profesor(cedula, nombre, correo, especialidad, materia))
        self.guardar_profesores_txt()
        print("Profesor registrado y guardado en profesores.txt.")

    def _cli_registrar_nota(self) -> None:
        cedula = self._solicitar_cedula("alumno")
        while True:
            alumno = self.obtener_alumno(cedula)
            print(
                f"Notas actuales: 1={alumno.notas[0]:.2f}, "
                f"2={alumno.notas[1]:.2f}, 3={alumno.notas[2]:.2f}"
            )
            numero_nota = int(
                input("¿Cuál nota deseas registrar/modificar? (1, 2 o 3): ").strip()
            )
            nota = float(input("Nueva nota (0-20): ").strip())
            anterior = self.modificar_nota_alumno(cedula, numero_nota, nota)
            self.guardar_alumnos_txt()
            print(f"Nota #{numero_nota} actualizada: {anterior:.2f} -> {nota:.2f}.")

            respuesta = (
                input("¿Deseas ingresar otra nota para este alumno? (s/n): ")
                .strip()
                .lower()
            )
            if respuesta in ("n", "no"):
                break
            if respuesta not in ("s", "si", "sí"):
                print("Respuesta no reconocida; volviendo al menú principal.")
                break

    def _cli_deshacer_nota(self) -> None:
        cedula = self._solicitar_cedula("alumno")
        eliminada = self.deshacer_nota_alumno(cedula)
        self.guardar_alumnos_txt()
        print(f"Última nota deshecha (LIFO): {eliminada}")

    def _cli_cola_certificados(self) -> None:
        cola = self.exportar_certificados_pendientes()
        if not cola:
            print("No hay alumnos aprobados. Se generó certificados_pendientes.txt vacío.")
            return
        print(f"\nCola FIFO exportada a '{self.ruta_certificados}':")
        for idx, a in enumerate(cola, start=1):
            prog = a.programa.tipo if a.programa else "N/A"
            print(f"  {idx}. [{a.cedula}] {a.nombre} - {prog} (Prom: {a.promedio():.2f})")


class TestSGADiplomadosOnline(unittest.TestCase):
    def test_alumno_nuevo_es_pendiente_no_reprobado(self) -> None:
        alumno = Alumno("V-404", "Pedro Ruiz", "pedro@test.com", Curso())
        self.assertEqual(alumno.notas, [0.0, 0.0, 0.0])
        self.assertEqual(alumno.estado_academico(), "PENDIENTE")
        self.assertFalse(alumno.esta_aprobado())

    def test_data_semilla_anexo_qa(self) -> None:
        sga = SGA_DiplomadosOnline()
        sga.registrar_alumno(Alumno("V-101", "Ana Silva", "ana@test.com", Curso()))
        sga.registrar_alumno(Alumno("V-202", "Carlos Pérez", "carlos@test.com", Diplomado()))
        sga.registrar_alumno(Alumno("V-303", "María Gómez", "maria@test.com", Bootcamp()))

        for idx, n in enumerate((10.0, 10.0, 10.0), start=1):
            sga.modificar_nota_alumno("V-101", idx, n)
        for idx, n in enumerate((14.0, 14.0, 13.0), start=1):
            sga.modificar_nota_alumno("V-202", idx, n)
        for idx, n in enumerate((20.0, 20.0, 13.0), start=1):
            sga.modificar_nota_alumno("V-303", idx, n)

        self.assertEqual(sga.obtener_alumno("V-101").estado_academico(), "APROBADO")
        self.assertEqual(sga.obtener_alumno("V-202").estado_academico(), "REPROBADO")
        self.assertEqual(sga.obtener_alumno("V-303").estado_academico(), "REPROBADO")

    def test_cargar_formato_7_columnas_con_promedio(self) -> None:
        tmp_dir = Path(self._testMethodName + "_tmp")
        tmp_dir.mkdir(exist_ok=True)
        try:
            (tmp_dir / "alumnos.txt").write_text(
                "V-101|Ana Silva|anasilva@gmail.com|Curso|10.00,10.00,10.00|10.00|APROBADO\n",
                encoding="utf-8",
            )
            sga = SGA_DiplomadosOnline(tmp_dir)
            sga.cargar_estado()
            alumno = sga.obtener_alumno("V-101")
            self.assertEqual(alumno.estado_academico(), "APROBADO")
            self.assertAlmostEqual(alumno.promedio(), 10.0)
        finally:
            for p in tmp_dir.iterdir():
                p.unlink()
            tmp_dir.rmdir()

    def test_eval_01_persistencia_ante_apagon(self) -> None:
        tmp_dir = Path(self._testMethodName + "_tmp")
        tmp_dir.mkdir(exist_ok=True)
        try:
            sga_sesion_1 = SGA_DiplomadosOnline(tmp_dir)
            sga_sesion_1.registrar_alumno(
                Alumno("V-999", "Prueba Apagón", "apagon@test.com", Curso())
            )
            sga_sesion_1.guardar_alumnos_txt()
            sga_sesion_1.modificar_nota_alumno("V-999", 1, 15.0)
            sga_sesion_1.guardar_alumnos_txt()
            del sga_sesion_1

            sga_sesion_2 = SGA_DiplomadosOnline(tmp_dir)
            sga_sesion_2.cargar_estado()
            alumno = sga_sesion_2.obtener_alumno("V-999")
            self.assertEqual(alumno.notas[0], 15.0)
            self.assertEqual(alumno.estado_academico(), "PENDIENTE")
        finally:
            for p in tmp_dir.iterdir():
                p.unlink()
            tmp_dir.rmdir()


if __name__ == "__main__":
    if "--test" in sys.argv:
        sys.argv.remove("--test")
        unittest.main(verbosity=2)
    else:
        SGA_DiplomadosOnline().ejecutar_menu()