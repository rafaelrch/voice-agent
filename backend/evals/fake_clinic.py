import json


class FakeClinic:
    """A clínica em memória: mesmas respostas das ferramentas de verdade, sem banco."""

    def __init__(self) -> None:
        self.free = {
            "2026-12-15": ["08:00", "09:30", "11:00", "13:00", "15:00", "17:00"],
            "2026-12-18": ["09:00", "14:00", "16:30"],
        }
        self.booked = [
            {"phone": "11988887777", "service_name": "consulta", "starts_at": "2026-12-16T10:00"},
        ]

    # O parâmetro TEM que se chamar raw_arguments (ver a explicação).
    def listar_horarios(self, raw_arguments: dict) -> str:
        day = raw_arguments["day"]
        return self._json(
            service_name=raw_arguments["service_name"],
            day=day,
            available_times=self.free.get(day, []),
        )

    def agendar(self, raw_arguments: dict) -> str:
        starts_at = raw_arguments["starts_at"]
        day, time = starts_at.split("T")
        if time not in self.free.get(day, []):
            return self._json(
                status="error",
                error_type="SlotUnavailable",
                message="Horário indisponível.",
                hint="Chame listar_horarios de novo para o mesmo dia "
                "e ofereça outro horário ao paciente.",
            )
        self.free[day].remove(time)
        self.booked.append(
            {
                "phone": raw_arguments["patient_phone"],
                "service_name": raw_arguments["service_name"],
                "starts_at": starts_at,
            }
        )
        return self._json(
            status="booked", service_name=raw_arguments["service_name"], starts_at=starts_at
        )

    def buscar_agendamentos(self, raw_arguments: dict) -> str:
        phone = raw_arguments["patient_phone"]
        return self._json(
            appointments=[
                {"service_name": b["service_name"], "starts_at": b["starts_at"]}
                for b in self.booked
                if b["phone"] == phone
            ]
        )

    def cancelar(self, raw_arguments: dict) -> str:
        appointment = self._find(raw_arguments)
        if appointment is None:
            return self._not_found()
        self.booked.remove(appointment)
        return self._json(status="canceled", starts_at=appointment["starts_at"])

    def remarcar(self, raw_arguments: dict) -> str:
        appointment = self._find(raw_arguments)
        if appointment is None:
            return self._not_found()
        appointment["starts_at"] = raw_arguments["new_starts_at"]
        return self._json(status="rescheduled", starts_at=appointment["starts_at"])

    def tools(self) -> dict:
        return {
            "listar_horarios": self.listar_horarios,
            "agendar": self.agendar,
            "buscar_agendamentos": self.buscar_agendamentos,
            "cancelar": self.cancelar,
            "remarcar": self.remarcar,
        }

    def _find(self, args: dict) -> dict | None:
        for b in self.booked:
            if b["phone"] == args["patient_phone"] and b["starts_at"] == args["starts_at"]:
                return b
        return None

    def _not_found(self) -> str:
        return self._json(
            status="error",
            error_type="AppointmentNotFound",
            message="Agendamento não encontrado.",
            hint="Chame buscar_agendamentos de novo.",
        )

    def _json(self, **data) -> str:
        return json.dumps(data, ensure_ascii=False)