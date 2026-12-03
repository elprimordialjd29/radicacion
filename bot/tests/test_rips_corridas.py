"""Pruebas de las líneas «corridas» del plano RIPS del SIE (sin SIE ni servidor). Correr:
    python3 bot/tests/test_rips_corridas.py

El SIE separa los campos con comas y NO protege las comas que trae el nombre del medicamento u otro servicio
(nomTecnologiaSalud): «NAPROXENO 2,5% 80 ml» llega partido en dos campos y el resto de la línea queda corrido.
Así viene del SIE (el archivo se guarda tal cual); la lectura tiene que volver a unir el nombre.
También: en el plano del SIE el motor asistencial no salta una sección por una «M» o «F» suelta en un nombre.
Datos inventados, con el formato exacto del plano del SIE."""
import os
import sys
from collections import Counter

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(AQUI, ".."))
sys.path.insert(0, os.path.join(AQUI, "..", "..", "worker"))
import rips_json as RJ  # noqa: E402
import motores as M  # noqa: E402

PAC = "1000000001"
MED_OK = f"FAC1,CC,{PAC},200010000001,,,2026-03-02 08:00,J00X,,01,11111-1,ACETAMINOFEN 500 MG TABLETA,500,168,C42998,1,10,5,CC,2000000002,0,0,05,0, ,1,|"
# una coma en el nombre (coma decimal): por posición, la cantidad salía de la unidad mínima (173)
MED_1C = f"FAC1,CC,{PAC},200010000001,,,2026-03-02 08:00,R074,,01,19948281-4,NAPROXENO 2,5% 80 ml LABINCO,0,173,C42994,173,1,1,CC,2000000002,0,0,05,0, ,2,|"
# tres comas en el nombre (lista de principios activos)
MED_3C = f"FAC1,CC,{PAC},200010000001,,,2026-03-16 08:34,H541,,01,52976-2,POLIMIXINA B, NEOMICINA, BETAMETASONA, LIDOCAINA,8,176,C42953,176,1,5,CC,2000000002,0,0,05,0,,3,|"
# la palabra que busca la matriz 3280 (ÁCIDO FÓLICO) va después de la coma
MED_FOL = f"FAC1,CC,{PAC},200010000001,,,2026-03-20 08:00,O990,,01,22222-1,SALES DE HIERRO 0,5 MG + ACIDO FOLICO 1 MG,0,0,C42998,1,30,30,CC,2000000002,0,0,05,0,,4,|"
OS_OK = f"FAC1,CC,{PAC},200010000001,,,2026-03-05 10:00,01,896100,SUMINISTRO DE GASAS,2,CC,2000000002,0,0,05,0,,1,|"
# por posición, la cantidad salía del pedazo « 5 SESIONES» del nombre
OS_1C = f"FAC1,CC,{PAC},200010000001,,,2026-03-06 10:00,01,896101,CURACION, 5 SESIONES,3,CC,2000000002,0,0,05,0,,2,|"
# traslado (código AT): igual, la cantidad salía de « 20 KM»
AT_1C = f"FAC1,CC,{PAC},200010000001,,,2026-03-07 10:00,03,601T01,TRASLADO BASICO, 20 KM,1,CC,2000000002,0,0,05,0,,3,|"


def plano(secciones):
    """Plano con el formato del SIE: marcador de apertura y cierre por sección y «   |» entre secciones."""
    out = []
    for nombre, lineas in secciones:
        marca = f"°---- ARCHIVO-{nombre} ----°|"
        out += [marca, *lineas, marca, "   |"]
    return "\r\n".join(out) + "\r\n"


TEXTO = plano([("USUARIOS", [f"CC,{PAC},04,1990-05-10,F,170,20001,01,NO,1,170,|"]),
               ("FACTURAS", ["900000001,FAC1,,,|"]),
               ("MEDICAMENTOS", [MED_OK, MED_1C, MED_3C, MED_FOL]),
               ("OTROS SERVICIOS", [OS_OK, OS_1C, AT_1C])])


def test_motor_asistencial_cuenta_la_cantidad_real():
    regs = M.registros_asistencial(TEXTO)
    veces = Counter(r[0] for r in regs)
    nombre = {r[0]: r[3] for r in regs}
    assert veces["11111-1"] == 10                       # línea normal: sin cambios
    assert veces["19948281-4"] == 1, veces["19948281-4"]    # antes: 173
    assert veces["52976-2"] == 1, veces["52976-2"]          # antes: 176
    assert veces["22222-1"] == 30, veces["22222-1"]
    assert nombre["19948281-4"] == "NAPROXENO 2,5% 80 ml LABINCO"
    assert nombre["52976-2"] == "POLIMIXINA B, NEOMICINA, BETAMETASONA, LIDOCAINA"
    assert veces["896100"] == 2                          # otro servicio normal: sin cambios
    assert veces["896101"] == 3, veces["896101"]         # antes: 5
    assert nombre["896101"] == "CURACION, 5 SESIONES"
    assert veces["601T01"] == 1, veces["601T01"]         # antes: 20
    assert nombre["601T01"] == "TRASLADO BASICO, 20 KM"
    assert {r[1] for r in regs} == {PAC}


def test_motor_3280_lee_el_nombre_completo():
    A = M._parsear_3280(TEXTO)
    nombres = {r["cups"]: r["nombre"] for r in A["medicamentos"]}
    assert nombres["19948281-4"] == "NAPROXENO 2,5% 80 ML LABINCO"
    assert "ACIDO FOLICO" in nombres["22222-1"]          # antes: «SALES DE HIERRO 0»
    assert all(r["num"] == PAC and r["fecha"].startswith("2026-03") for r in A["medicamentos"])
    otros = {r["cups"]: r["nombre"] for r in A["otrosServicios"]}
    assert otros["896101"] == "CURACION, 5 SESIONES"


def test_json_2275_y_todos_siguen_bien():
    # el convertidor a JSON (y los motores TODOS, catálogo y curso de vida) ya unían el nombre: que no se dañe
    meds = RJ.a_json(TEXTO)[0]["usuarios"][0]["servicios"]["medicamentos"]
    por_cod = {m["codTecnologiaSalud"]: m for m in meds}
    assert por_cod["19948281-4"]["nomTecnologiaSalud"] == "NAPROXENO 2,5% 80 ml LABINCO"
    assert por_cod["19948281-4"]["cantidadMedicamento"] == 1
    assert por_cod["19948281-4"]["unidadMinDispensa"] == 173
    assert por_cod["52976-2"]["cantidadMedicamento"] == 1 and por_cod["52976-2"]["consecutivo"] == 3


def test_consulta_con_coma_en_la_autorizacion():
    # en consultas el único texto libre es el número de autorización («+M,G» en un RIPS real): el resto no se corre
    con = f"FAC1,CC,{PAC},200010000001,2026-03-02 08:00,AUT,77,890201,01,01,328,11,40,Z003,,,,01,CC,2000000002,0,05,0,,5,|"
    texto = plano([("USUARIOS", [f"CC,{PAC},04,1990-05-10,F,170,20001,01,NO,1,170,|"]),
                   ("FACTURAS", ["900000001,FAC1,,,|"]), ("CONSULTAS", [con])])
    c = RJ.a_json(texto)[0]["usuarios"][0]["servicios"]["consultas"][0]
    assert c["numAutorizacion"] == "AUT,77", c["numAutorizacion"]
    assert c["codConsulta"] == "890201" and c["modalidadGrupoServicioTecSal"] == "01", c["codConsulta"]
    assert c["consecutivo"] == 5
    assert [r["cups"] for r in M._parsear_3280(texto)["consultas"]] == ["890201"]


def test_motor_asistencial_no_salta_la_seccion_por_una_m_o_f_suelta():
    # en el plano del SIE cada sección trae su encabezado: una línea con fecha y una «M» o «F» suelta en el nombre
    # («CONSEJERIA EN LACTANCIA M», «SONDA FOLEY N.12 X UNDSONDA F») no es el comienzo de los USUARIOS
    lineas = [f"FAC1,CC,{PAC},200010000001,,,2026-03-05 10:00,01,890305,CONSEJERIA EN LACTANCIA M,1,CC,2000000002,0,0,05,0,,1,|",
              f"FAC1,CC,{PAC},200010000001,,,2026-03-06 10:00,01,896100,SUMINISTRO DE GASAS,2,CC,2000000002,0,0,05,0,,2,|",
              f"FAC1,CC,{PAC},200010000001,,,2026-03-07 10:00,01,896102,SONDA FOLEY N.12 X UNDSONDA F,3,CC,2000000002,0,0,05,0,,3,|"]
    urg = f"FAC1,CC,{PAC},200010000001,13,R51X,,,,,01,,2026-03-08 10:00,1,|"
    texto = plano([("USUARIOS", [f"CC,{PAC},04,1990-05-10,F,170,20001,01,NO,1,170,|"]),
                   ("FACTURAS", ["900000001,FAC1,,,|"]), ("URGENCIAS", [urg]),
                   ("MEDICAMENTOS", [MED_OK]), ("OTROS SERVICIOS", lineas)])
    veces = Counter(r[0] for r in M.registros_asistencial(texto))
    assert veces["890305"] == 1 and veces["896100"] == 2 and veces["896102"] == 3, dict(veces)
    assert veces["URGBC"] == 1 and veces["11111-1"] == 10, dict(veces)
    assert sum(veces.values()) == 17, dict(veces)            # los usuarios no se cuentan


# ---- TXT que entrega la app (tablero, unificado y apps conectadas): sin líneas corridas
def _igual_salvo_coma(antes, despues):
    """¿Se lee igual? Mismos campos y valores; el único cambio permitido: la coma de un texto pasa a punto."""
    if isinstance(antes, dict):
        return antes.keys() == despues.keys() and all(_igual_salvo_coma(antes[k], despues[k]) for k in antes)
    if isinstance(antes, list):
        return len(antes) == len(despues) and all(_igual_salvo_coma(a, d) for a, d in zip(antes, despues))
    return (antes.replace(",", ".") if isinstance(antes, str) else antes) == despues


def test_txt_entregado_sin_lineas_corridas():
    cuenta = Counter()
    out = RJ.alinear_plano(TEXTO, cuenta)
    lineas = out.split("\r\n")
    assert MED_1C.replace("NAPROXENO 2,5%", "NAPROXENO 2.5%") in lineas
    assert MED_3C.replace("B, NEOMICINA, BETAMETASONA,", "B. NEOMICINA. BETAMETASONA.") in lineas
    assert MED_FOL.replace("0,5 MG", "0.5 MG") in lineas
    assert OS_1C.replace("CURACION, 5", "CURACION. 5") in lineas
    assert AT_1C.replace("BASICO, 20", "BASICO. 20") in lineas
    assert MED_OK in lineas and OS_OK in lineas                       # las líneas buenas no se tocan
    # cada línea queda con el número de campos de su sección
    sec = RJ.leer_plano(out)
    for clave, (_, campos, _) in RJ.SERVICIOS.items():
        assert all(len(RJ._campos(l)) == 3 + len(campos) for l in sec.get(clave, [])), clave
    # y se lee igual que el original: códigos, cantidades, fechas, documentos y valores idénticos
    assert _igual_salvo_coma(RJ.a_json(TEXTO), RJ.a_json(out))
    assert cuenta == {("MEDICAMENTOS", "arreglada"): 3, ("OTROS", "arreglada"): 2}, cuenta
    # el unificado de varios meses también sale sin líneas corridas
    assert RJ.alinear_plano(RJ.unir_planos([TEXTO, TEXTO])).count("NAPROXENO 2.5%") == 2


def test_txt_arreglado_solo_cambia_las_comas_del_texto():
    datos = TEXTO.encode("latin-1")
    out = RJ.alinear_bytes(datos)
    assert len(out) == len(datos)
    dif = [i for i in range(len(datos)) if datos[i] != out[i]]
    assert all(datos[i:i + 1] == b"," and out[i:i + 1] == b"." for i in dif)
    assert len(dif) == 1 + 3 + 1 + 1 + 1          # naproxeno, polimixina (3), sales de hierro, curación, traslado


def test_txt_sin_corridas_sale_identico_byte_por_byte():
    # «Ñ», «°» y el byte 0x85 («…» en Windows-1252) deben pasar tal cual, en Latin-1 y en UTF-8
    os_raro = OS_OK.replace("SUMINISTRO DE GASAS", "BAÑO DE ASIENTO\x85")
    texto = plano([("USUARIOS", [f"CC,{PAC},04,1990-05-10,F,170,20001,01,NO,1,170,|"]),
                   ("FACTURAS", ["900000001,FAC1,,,|"]), ("MEDICAMENTOS", [MED_OK]),
                   ("OTROS SERVICIOS", [OS_OK, os_raro])])
    for codif in ("latin-1", "utf-8"):
        datos = texto.encode(codif)
        assert RJ.alinear_bytes(datos) == datos, codif
    assert RJ.alinear_bytes(b"") == b""


def test_consulta_con_coma_en_la_autorizacion_sale_alineada():
    con = f"FAC1,CC,{PAC},200010000001,2026-03-02 08:00,AUT,77,890201,01,01,328,11,40,Z003,,,,01,CC,2000000002,0,05,0,,5,|"
    texto = plano([("USUARIOS", [f"CC,{PAC},04,1990-05-10,F,170,20001,01,NO,1,170,|"]),
                   ("FACTURAS", ["900000001,FAC1,,,|"]), ("CONSULTAS", [con])])
    assert con.replace("AUT,77", "AUT.77") in RJ.alinear_plano(texto).split("\r\n")


def test_linea_que_no_cuadra_queda_como_vino():
    # la coma de más está en la autorización y no en el nombre: unir el nombre dejaría la fecha fuera de su
    # sitio → la línea se entrega tal cual vino del SIE (no se inventa nada)
    raro = MED_OK.replace(",,,2026-03-02", ",AUT,1,,2026-03-02")
    texto = plano([("USUARIOS", [f"CC,{PAC},04,1990-05-10,F,170,20001,01,NO,1,170,|"]),
                   ("FACTURAS", ["900000001,FAC1,,,|"]), ("MEDICAMENTOS", [raro, MED_1C])])
    cuenta = Counter()
    out = RJ.alinear_plano(texto, cuenta)
    assert raro in out.split("\r\n")
    assert cuenta == {("MEDICAMENTOS", "no cuadra"): 1, ("MEDICAMENTOS", "arreglada"): 1}, cuenta


if __name__ == "__main__":
    pruebas = [v for k, v in dict(globals()).items() if k.startswith("test_")]
    fallas = 0
    for t in pruebas:
        try:
            t()
            print("ok   ", t.__name__)
        except AssertionError as e:
            fallas += 1
            print("FALLA", t.__name__, e)
    print(f"{len(pruebas) - fallas} de {len(pruebas)} pruebas bien")
    sys.exit(1 if fallas else 0)
