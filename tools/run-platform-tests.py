#!/usr/bin/env python3
"""Run acceptance tests in a newly created, isolated 1C file infobase.

Requires the installed 1C thick client/Designer and an accessible display.
The real project and existing infobases are never loaded or modified in place.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import uuid


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--platform', type=Path, required=True, help='Path to the 1cv8 executable')
    args = parser.parse_args()
    repo = Path(__file__).resolve().parents[1]
    work = Path(tempfile.mkdtemp(prefix='billing-acceptance-'))
    source = work / 'src'
    shutil.copytree(repo / 'src', source)
    print(f'Test directory: {work}', flush=True)

    name = 'ПриемочныеТестыЖКХ'
    metadata = (source / 'CommonModules/УчетЖКХ.xml').read_text(encoding='utf-8-sig')
    metadata = metadata.replace('УчетЖКХ', name).replace('<ServerCall>false</ServerCall>', '<ServerCall>true</ServerCall>')
    for old in set(re.findall(r'[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}', metadata)):
        metadata = metadata.replace(old, str(uuid.uuid4()))
    (source / f'CommonModules/{name}.xml').write_text(metadata, encoding='utf-8-sig')
    module = source / f'CommonModules/{name}/Ext/Module.bsl'
    module.parent.mkdir(parents=True)
    shutil.copyfile(repo / 'tests/AcceptanceTests.bsl', module)
    config = source / 'Configuration.xml'
    text = config.read_text(encoding='utf-8-sig')
    text = text.replace('<CommonModule>УчетЖКХ</CommonModule>', f'<CommonModule>УчетЖКХ</CommonModule>\n\t\t\t<CommonModule>{name}</CommonModule>')
    config.write_text(text, encoding='utf-8-sig')
    (source / 'Ext/ManagedApplicationModule.bsl').write_text('''Процедура ПриНачалеРаботыСистемы()
    Части = СтрРазделить(ПараметрЗапуска, "|");
    Попытка
        Если Части.Количество() = 1 Тогда
            Результат = ПриемочныеТестыЖКХ.ПрогнатьПроверки();
            Данные = ПриемочныеТестыЖКХ.ДанныеПечати();
            Квитанция = ПолучитьФорму("Обработка.Квитанции.Форма.Форма");
            Квитанция.ЛицевойСчет = Данные.ЛицевойСчет;
            Квитанция.Месяц = Дата(2026, 11, 1);
            Квитанция.Сформировать(Неопределено);
            Квитанция.ПечатныйДокумент.Записать(Части[0] + ".receipt.pdf", ТипФайлаТабличногоДокумента.PDF);
            Чек = ПолучитьФорму("Обработка.ПечатьЧека.Форма.Форма", Новый Структура("Оплата", Данные.Оплата));
            Чек.ПечатныйДокумент.Записать(Части[0] + ".check.pdf", ТипФайлаТабличногоДокумента.PDF);
            ПриемочныеТестыЖКХ.ПодготовитьПользователей();
        ИначеЕсли Части[1] = "cashier" Тогда
            Результат = ПриемочныеТестыЖКХ.ПроверитьКассира();
        Иначе
            Результат = ПриемочныеТестыЖКХ.ПроверитьБухгалтера();
        КонецЕсли;
    Исключение
        Результат = "FAIL: " + ПодробноеПредставлениеОшибки(ИнформацияОбОшибке());
    КонецПопытки;
    ФайлРезультата = Новый ЗаписьТекста(Части[0], "UTF-8");
    ФайлРезультата.ЗаписатьСтроку(Результат);
    ФайлРезультата.Закрыть();
    ЗавершитьРаботуСистемы(Ложь);
КонецПроцедуры
''', encoding='utf-8-sig')

    def run(label: str, *parameters: str) -> None:
        log = work / f'{label}.log'
        command = [str(args.platform), *parameters, '/DisableStartupDialogs', '/Out', str(log)]
        completed = subprocess.run(command, timeout=120, capture_output=True, text=True)
        content = log.read_text(encoding='utf-8-sig') if log.exists() else ''
        print(f'{label}: exit={completed.returncode} (log: {log})', flush=True)
        if completed.returncode:
            print(content, flush=True)
            raise SystemExit(completed.stderr or completed.stdout or content or f'{label} failed')

    database = work / 'database'
    run('create', 'CREATEINFOBASE', f'File="{database}";Locale="ru_RU";')
    run('load', 'DESIGNER', '/F', str(database), '/LoadConfigFromFiles', str(source), '/UpdateDBCfg')
    run('check', 'DESIGNER', '/F', str(database), '/CheckConfig', '-Server', '-ThinClient', '-ExternalConnection')
    cases = [('acceptance', None, None), ('cashier', 'ТестКассир', 'cashier'), ('accountant', 'ТестБухгалтер', 'accountant')]
    for label, user, mode in cases:
        result = work / f'{label}-result.txt'
        parameters = ['ENTERPRISE', '/F', str(database), '/C', str(result) + (f'|{mode}' if mode else '')]
        if user:
            # Fixed credentials belong only to these throwaway fixture users.
            parameters += ['/N', user, '/P', 'Billing-Test-Only-2026']
        run(label, *parameters)
        if not result.exists():
            raise SystemExit('1C did not produce the acceptance result; inspect the logs in ' + str(work))
        report = result.read_text(encoding='utf-8-sig').strip()
        print(report, flush=True)
        if not report.startswith('OK:'):
            raise SystemExit(1)



if __name__ == '__main__':
    main()
