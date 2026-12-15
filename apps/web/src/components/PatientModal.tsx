"use client";

import React, { useState } from "react";
import { UserPlus, X } from "lucide-react";
import { api, DoctorItem, PatientSummary } from "@/lib/api";

interface Props {
  doctors: DoctorItem[];
  defaultDoctorId?: string;
  onClose: () => void;
  onCreated: (patient: PatientSummary) => void;
}

export default function PatientModal({ doctors, defaultDoctorId, onClose, onCreated }: Props) {
  const [fullName, setFullName] = useState("");
  const [birthDate, setBirthDate] = useState("1980-06-15");
  const [sex, setSex] = useState("F");
  const [cpf, setCpf] = useState("");
  const [primaryDoctorId, setPrimaryDoctorId] = useState(defaultDoctorId || doctors[0]?.id || "");
  const [phone, setPhone] = useState("+5511999990003");
  const [contactLabel, setContactLabel] = useState("Próprio");
  const [relationshipType, setRelationshipType] = useState("self");
  const [allergies, setAllergies] = useState("");
  const [conditions, setConditions] = useState("");
  const [saving, setSaving] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    try {
      const created = await api.createPatient({
        full_name: fullName,
        birth_date: birthDate,
        sex,
        cpf: cpf || null,
        primary_doctor_id: primaryDoctorId || null,
        phone_e164: phone,
        contact_label: contactLabel,
        relationship_type: relationshipType,
        allergies_text: allergies || null,
        chronic_conditions_text: conditions || null,
      });
      onCreated(created);
    } catch (err) {
      alert(err instanceof Error ? err.message : "Erro ao cadastrar paciente");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 bg-slate-900/50 backdrop-blur-sm flex items-center justify-center p-4">
      <div className="bg-white rounded-2xl shadow-2xl w-full max-w-lg overflow-hidden">
        <div className="px-5 py-4 bg-brand-700 text-white flex items-center justify-between">
          <div className="flex items-center gap-2">
            <UserPlus className="w-4 h-4" />
            <h3 className="text-sm font-semibold">Cadastrar Novo Paciente</h3>
          </div>
          <button onClick={onClose} className="p-1 hover:bg-white/10 rounded-lg">
            <X className="w-4 h-4" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="p-5 space-y-3.5 text-xs">
          <div>
            <label className="block font-semibold text-slate-700 mb-1">Nome Completo</label>
            <input
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
              placeholder="Ex: Roberto Alves Neto"
              className="w-full border border-slate-300 rounded-lg px-3 py-2"
              required
            />
          </div>

          <div className="grid grid-cols-3 gap-2.5">
            <div>
              <label className="block font-semibold text-slate-700 mb-1">Nascimento</label>
              <input
                type="date"
                value={birthDate}
                onChange={(e) => setBirthDate(e.target.value)}
                className="w-full border border-slate-300 rounded-lg px-2.5 py-2"
                required
              />
            </div>
            <div>
              <label className="block font-semibold text-slate-700 mb-1">Sexo</label>
              <select
                value={sex}
                onChange={(e) => setSex(e.target.value)}
                className="w-full border border-slate-300 rounded-lg px-2.5 py-2"
              >
                <option value="F">Feminino</option>
                <option value="M">Masculino</option>
              </select>
            </div>
            <div>
              <label className="block font-semibold text-slate-700 mb-1">CPF (opcional)</label>
              <input
                value={cpf}
                onChange={(e) => setCpf(e.target.value)}
                placeholder="000.000.000-00"
                className="w-full border border-slate-300 rounded-lg px-2.5 py-2"
              />
            </div>
          </div>

          <div className="grid grid-cols-3 gap-2.5">
            <div className="col-span-2">
              <label className="block font-semibold text-slate-700 mb-1">WhatsApp (E.164)</label>
              <input
                value={phone}
                onChange={(e) => setPhone(e.target.value)}
                placeholder="+5511999990003"
                className="w-full border border-slate-300 rounded-lg px-3 py-2 font-mono"
                required
              />
            </div>
            <div>
              <label className="block font-semibold text-slate-700 mb-1">Vínculo</label>
              <select
                value={relationshipType}
                onChange={(e) => {
                  setRelationshipType(e.target.value);
                  setContactLabel(e.target.value === "self" ? "Próprio" : "Familiar");
                }}
                className="w-full border border-slate-300 rounded-lg px-2.5 py-2"
              >
                <option value="self">Próprio</option>
                <option value="family">Familiar</option>
                <option value="caregiver">Cuidador</option>
              </select>
            </div>
          </div>

          <div>
            <label className="block font-semibold text-slate-700 mb-1">Médico Responsável na Clínica</label>
            <select
              value={primaryDoctorId}
              onChange={(e) => setPrimaryDoctorId(e.target.value)}
              className="w-full border border-slate-300 rounded-lg px-2.5 py-2 bg-white"
            >
              {doctors.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.full_name} {d.specialty ? `— ${d.specialty}` : ""}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="block font-semibold text-slate-700 mb-1">Alergias conhecidas</label>
            <input
              value={allergies}
              onChange={(e) => setAllergies(e.target.value)}
              placeholder="Ex: Nega alergias / Dipirona"
              className="w-full border border-slate-300 rounded-lg px-3 py-2"
            />
          </div>

          <div>
            <label className="block font-semibold text-slate-700 mb-1">Condições crônicas / acompanhamento</label>
            <input
              value={conditions}
              onChange={(e) => setConditions(e.target.value)}
              placeholder="Ex: Hipertensão, DM2, Hipotireoidismo"
              className="w-full border border-slate-300 rounded-lg px-3 py-2"
            />
          </div>

          <div className="flex justify-end gap-2 pt-2">
            <button
              type="button"
              onClick={onClose}
              className="px-4 py-2 text-slate-600 hover:bg-slate-100 rounded-lg font-medium"
            >
              Cancelar
            </button>
            <button
              type="submit"
              disabled={saving}
              className="px-4 py-2 bg-brand-700 hover:bg-brand-800 text-white rounded-lg font-semibold disabled:opacity-50"
            >
              {saving ? "Salvando..." : "Salvar Paciente"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
