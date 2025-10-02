import streamlit as st
import pandas as pd
import os
import json
from datetime import datetime, timezone
from typing import Dict, List, Optional, Any

from api import classify_claim

# Configuration
DATA_FILE = "claims.csv"
ADMIN_PASSWORD = "OzonExpress2025"

def load_data() -> pd.DataFrame:
    """Load claims data from persistent storage"""
    if os.path.exists(DATA_FILE):
        try:
            df = pd.read_csv(DATA_FILE)
            # Ensure proper data types - handle ISO8601 format
            df['timestamp'] = pd.to_datetime(df['timestamp'], format='ISO8601')
            df['is_late_delivery'] = df['is_late_delivery'].astype(bool)
            print(f"DEBUG - Loaded {len(df)} claims from {DATA_FILE}")
            return df
        except Exception as e:
            print(f"DEBUG - Error loading data: {e}")
            pass
    
    return pd.DataFrame(columns=[
        "timestamp", "order_id", "customer_id", "claim_text", 
        "category", "response_title", "response_body", "is_late_delivery", "sla_status"
    ])


def save_claim(claim_data: Dict[str, Any]) -> None:
    """Persist claim data to storage"""
    df = load_data()
    new_row = pd.DataFrame([claim_data])
    df = pd.concat([df, new_row], ignore_index=True)
    df.to_csv(DATA_FILE, index=False)


def calculate_sla_status(customer_city: str, order_date: str) -> Dict[str, Any]:
    """Calculate SLA status based on city and order date"""
    # SLA tiers for Moroccan cities
    sla_tiers = {
        "Casablanca": 24, "Rabat": 24, "Salé": 24, "Témara": 24,
        "Marrakech": 48, "Fes": 48, "Tanger": 48, "Meknès": 48,
        "Agadir": 72, "Oujda": 72, "Tétouan": 72, "Safi": 72
    }
    
    # Get SLA hours for the city
    sla_hours = sla_tiers.get(customer_city, 72)  # Default to 72 hours
    
    try:
        # Parse order date
        from datetime import datetime
        order_datetime = datetime.strptime(order_date, '%Y-%m-%d')
        current_datetime = datetime.now()
        
        # Calculate elapsed time in hours
        elapsed_hours = (current_datetime - order_datetime).total_seconds() / 3600
        
        # Determine SLA status
        is_breached = elapsed_hours > sla_hours
        
        return {
            "is_breached": is_breached,
            "elapsed_hours": elapsed_hours,
            "sla_hours": sla_hours,
            "status": "SLA Violé" if is_breached else "Dans les Délais SLA"
        }
    except Exception as e:
        print(f"DEBUG - SLA calculation error: {e}")
        return {
            "is_breached": False,
            "elapsed_hours": 0,
            "sla_hours": sla_hours,
            "status": "Dans les Délais SLA"
        }


def extract_claim_metadata(api_response: Dict[str, Any], customer_city: str = "", order_date: str = "") -> Dict[str, Any]:
    """Extract structured metadata from API response"""
    metadata = {
        "is_late_delivery": False,
        "category": "Unknown",
        "response_title": "",
        "response_body": "",
        "sla_status": "Unknown"
    }
    
    # Debug: Print the API response structure
    print(f"DEBUG - API Response: {api_response}")
    
    try:
        # Extract late delivery classification
        if "agentFlowExecutedData" in api_response:
            for node in api_response["agentFlowExecutedData"]:
                if "state" in node and "late_delivery" in node["state"]:
                    metadata["is_late_delivery"] = node["state"]["late_delivery"] == 1
                    print(f"DEBUG - Found late_delivery: {node['state']['late_delivery']}")
                    break
        
        # Extract response content
        if "text" in api_response:
            try:
                message_data = json.loads(api_response["text"])
                metadata["response_title"] = message_data.get("Message Title", "")
                metadata["response_body"] = message_data.get("Message Body", "")
                
                # Determine category from response
                title_lower = metadata["response_title"].lower()
                body_lower = metadata["response_body"].lower()
                
                # Check for late delivery responses
                if "update on your" in title_lower or "apology for your" in title_lower:
                    metadata["category"] = "Late Delivery"
                    
                    # Calculate SLA status using our own logic
                    if customer_city and order_date:
                        sla_calc = calculate_sla_status(customer_city, order_date)
                        metadata["sla_status"] = sla_calc["status"]
                        metadata["is_late_delivery"] = sla_calc["is_breached"]
                        
                        print(f"DEBUG - SLA Calculation: {sla_calc}")
                        
                        # Generate appropriate French response based on SLA status
                        if sla_calc["is_breached"]:
                            metadata["response_title"] = "Excuses pour Votre Commande OzonExpress en Retard"
                            metadata["response_body"] = f"Nous nous excusons sincèrement pour le retard. Nous avons confirmé que votre commande a dépassé le délai de livraison attendu de **{sla_calc['sla_hours']}** heures pour votre ville. Nous avons escaladé ce problème à notre équipe spécialisée pour une action et une résolution immédiates."
                        else:
                            metadata["response_title"] = "Mise à Jour de Votre Commande OzonExpress"
                            metadata["response_body"] = "Bonjour ! Nous avons vérifié votre commande et elle est toujours dans notre délai de livraison prévu pour votre ville. Nous anticipons qu'elle arrivera bientôt. Merci pour votre patience !"
                    else:
                        # Fallback to API response if no city/date provided
                        if "apology" in title_lower:
                            metadata["sla_status"] = "SLA Violé"
                        else:
                            metadata["sla_status"] = "Dans les Délais SLA"
                        
                        # Translate English responses to French
                        if "update on your ozonexpress order" in title_lower:
                            metadata["response_title"] = "Mise à Jour de Votre Commande OzonExpress"
                            metadata["response_body"] = "Bonjour ! Nous avons vérifié votre commande et elle est toujours dans notre délai de livraison prévu pour votre ville. Nous anticipons qu'elle arrivera bientôt. Merci pour votre patience !"
                        elif "apology for your late ozonexpress order" in title_lower:
                            metadata["response_title"] = "Excuses pour Votre Commande OzonExpress en Retard"
                            metadata["response_body"] = "Nous nous excusons sincèrement pour le retard. Nous avons confirmé que votre commande a dépassé le délai de livraison attendu pour votre ville. Nous avons escaladé ce problème à notre équipe spécialisée pour une action et une résolution immédiates."
                elif "veuillez fournir" in title_lower or "ville et la date" in title_lower:
                    metadata["category"] = "Late Delivery"
                    metadata["sla_status"] = "En Attente"
                elif "late" in title_lower or "delay" in title_lower:
                    metadata["category"] = "Late Delivery"
                    metadata["sla_status"] = "SLA Violé" if "apology" in title_lower else "Dans les Délais SLA"
                elif "damaged" in title_lower:
                    metadata["category"] = "Damaged Product"
                elif "missing" in title_lower:
                    metadata["category"] = "Missing Item"
                elif "incorrect" in title_lower:
                    metadata["category"] = "Incorrect Order"
                elif "billing" in title_lower:
                    metadata["category"] = "Billing Issue"
                elif "quality" in title_lower:
                    metadata["category"] = "Quality Complaint"
                else:
                    # Default to Late Delivery if we have a response but no clear category
                    metadata["category"] = "Late Delivery"
                    metadata["sla_status"] = "Dans les Délais SLA"
                    
            except json.JSONDecodeError:
                # If JSON parsing fails, check if it's a direct text response
                text_content = api_response["text"]
                text_lower = text_content.lower()
                
                print(f"DEBUG - Text content: {text_content}")
                
                # Check for French responses asking for more details
                if any(phrase in text_lower for phrase in [
                    "provide the following details", 
                    "veuillez fournir", 
                    "informations nécessaires",
                    "ville de livraison",
                    "date de la commande",
                    "votre ville et la date"
                ]):
                    metadata["category"] = "Late Delivery"
                    metadata["response_title"] = "Informations Supplémentaires Requises"
                    metadata["response_body"] = text_content
                    metadata["sla_status"] = "En Attente"
                # Check for French responses about delivery status
                elif any(phrase in text_lower for phrase in [
                    "livraison", "delivery", "colis", "package", "arrivé", "arrived"
                ]):
                    metadata["category"] = "Late Delivery"
                    metadata["response_title"] = "Statut de Livraison"
                    metadata["response_body"] = text_content
                    metadata["sla_status"] = "En Cours"
                else:
                    metadata["response_title"] = "Demande de Service"
                    metadata["response_body"] = text_content
                    metadata["category"] = "General Inquiry"
                    metadata["sla_status"] = "En Cours"
                
    except Exception as e:
        print(f"DEBUG - Exception in extract_claim_metadata: {e}")
        pass
    
    print(f"DEBUG - Final metadata: {metadata}")
    return metadata


def generate_fallback_response(category: str, order_id: str, customer_city: str) -> Dict[str, str]:
    """Generate professional response for non-late delivery claims"""
    responses = {
        "Damaged Product": {
            "title": "Résolution Qualité Produit",
            "body": f"Nous avons initié un examen qualité pour la commande {order_id}. Un remplacement sera expédié dans les 2-3 jours ouvrables, et notre équipe logistique organisera la collecte de l'article affecté."
        },
        "Missing Item": {
            "title": "Finalisation de Commande",
            "body": f"L'article manquant de la commande {order_id} a été identifié et est en préparation pour expédition immédiate. Vous recevrez les informations de suivi dans les 24 heures."
        },
        "Incorrect Order": {
            "title": "Correction de Commande",
            "body": f"Nous avons identifié l'écart dans la commande {order_id}. Les articles corrects sont en préparation, et notre équipe coordonnera le processus d'échange."
        },
        "Billing Issue": {
            "title": "Résolution Facturation",
            "body": f"Votre demande de facturation pour la commande {order_id} a été transmise à notre équipe financière. La résolution sera fournie dans les 24-48 heures."
        },
        "Quality Complaint": {
            "title": "Assurance Qualité",
            "body": f"Votre préoccupation concernant la qualité de la commande {order_id} a été documentée et transmise à notre équipe d'assurance qualité pour examen immédiat."
        },
        "General Inquiry": {
            "title": "Demande de Service",
            "body": f"Votre demande concernant la commande {order_id} a été reçue et est en cours de traitement par notre équipe de service client."
        }
    }
    
    return responses.get(category, {
        "title": "Demande de Service",
        "body": f"Votre demande concernant la commande {order_id} a été reçue et est en cours de traitement par notre équipe de service client."
    })


def main() -> None:
    st.set_page_config(
        page_title="OzonExpress Claims Management System",
        page_icon="🚀",
        layout="wide",
        initial_sidebar_state="expanded"
    )
    
    # Professional header
    st.markdown("""
    <div style="text-align: center; padding: 1rem 0; border-bottom: 2px solid #1f77b4;">
        <h1 style="color: #1f77b4; margin: 0;">Système de Gestion des Réclamations OzonExpress</h1>
        <p style="color: #666; margin: 0.5rem 0 0 0;">Automatisation du Service Client par IA</p>
    </div>
    """, unsafe_allow_html=True)
    
    # Navigation
    with st.sidebar:
        st.markdown("### Navigation")
        mode = st.selectbox(
            "Sélectionner l'Interface",
            ["Portail des Réclamations", "Tableau de Bord Service Client", "Console Administrative"],
            help="Choisissez l'interface appropriée pour votre rôle"
        )
    
    if mode == "Portail des Réclamations":
        customer_claims_portal()
    elif mode == "Tableau de Bord Service Client":
        customer_service_dashboard()
    elif mode == "Console Administrative":
        administrative_console()


def customer_claims_portal() -> None:
    """Interface professionnelle de soumission de réclamations clients"""
    
    st.markdown("### Portail des Réclamations Clients")
    st.markdown("Soumettez votre demande de service et recevez une assistance immédiate alimentée par l'IA.")
    
    # Create two columns for better layout
    col1, col2 = st.columns([2, 1])
    
    with col1:
        with st.form("claim_submission", clear_on_submit=True):
            st.markdown("#### Détails de la Demande de Service")
            
            # Order information
            order_id = st.text_input(
                "Numéro de Référence de Commande",
                placeholder="Saisissez votre numéro de commande",
                help="Votre identifiant de commande unique"
            )
            
            customer_id = st.text_input(
                "Identifiant Client",
                placeholder="Saisissez votre identifiant client",
                help="Votre identifiant de compte"
            )
            
            # Service request description
            claim_text = st.text_area(
                "Description de la Demande de Service",
                placeholder="Veuillez fournir une description détaillée de votre demande ou préoccupation...",
                height=120,
                help="Soyez précis sur le problème pour assurer un traitement précis"
            )
            
            # Location and timing information
            st.markdown("#### Informations Supplémentaires")
            col_a, col_b = st.columns(2)
            
            with col_a:
                customer_city = st.selectbox(
                    "Ville de Livraison",
                    ["", "Casablanca", "Rabat", "Salé", "Témara", "Marrakech", "Fes", "Tanger", "Meknès", "Agadir", "Oujda", "Tétouan", "Safi"],
                    help="Requis pour les demandes liées à la livraison"
                )
            
            with col_b:
                order_date = st.date_input(
                    "Date de Commande",
                    help="Quand cette commande a-t-elle été passée ?"
                )
            
            submitted = st.form_submit_button("Soumettre la Demande de Service", type="primary")

    with col2:
        st.markdown("#### Informations Système")
        st.info("""
        **Temps de Traitement:** Réponse immédiate
        
        **Catégories Prises en Charge:**
        - Statut de Livraison
        - Qualité Produit
        - Corrections de Commande
        - Demandes de Facturation
        - Demandes de Service
        
        **Surveillance SLA:** Active
        """)

    if submitted:
        if not claim_text.strip():
            st.error("Veuillez fournir une description de votre demande de service.")
        elif not customer_city or not order_date:
            st.warning("Pour les demandes liées à la livraison, veuillez fournir à la fois la ville et la date de commande.")
        else:
            with st.spinner("Traitement de votre demande..."):
                try:
                    # Process the claim
                    api_response = classify_claim(
                        claim_text=claim_text,
                        claim_id=order_id,
                        customer_city=customer_city,
                        order_date=order_date
                    )
                    
                    # Extract metadata
                    metadata = extract_claim_metadata(api_response, customer_city, order_date.strftime('%Y-%m-%d'))
                    
                    # Generate fallback response if needed
                    if not metadata["response_title"]:
                        fallback = generate_fallback_response(metadata["category"], order_id, customer_city)
                        metadata["response_title"] = fallback["title"]
                        metadata["response_body"] = fallback["body"]
                    
                    # Prepare claim data
                    claim_data = {
                        "timestamp": datetime.now(timezone.utc).isoformat(),
                        "order_id": order_id,
                        "customer_id": customer_id,
                        "claim_text": claim_text,
                        "category": metadata["category"],
                        "response_title": metadata["response_title"],
                        "response_body": metadata["response_body"],
                        "is_late_delivery": metadata["is_late_delivery"],
                        "sla_status": metadata["sla_status"]
                    }
                    
                    # Save the claim
                    save_claim(claim_data)
                    
                    # Display results
                    st.success("Demande de service soumise avec succès !")
                    
                    # Professional response display
                    st.markdown("#### Réponse du Service")
                    
                    col_resp1, col_resp2 = st.columns([1, 2])
                    
                    with col_resp1:
                        st.metric("Catégorie", metadata["category"])
                        st.metric("Statut SLA", metadata["sla_status"])
                        if metadata["is_late_delivery"]:
                            st.metric("Priorité", "Élevée")
                    
                    with col_resp2:
                        st.markdown(f"**{metadata['response_title']}**")
                        st.markdown(metadata['response_body'])
                    
                    st.info("Votre demande a été enregistrée. Référencez cette soumission pour les demandes futures.")
                    
                except Exception as e:
                    st.error("Service temporairement indisponible. Veuillez réessayer ou contacter le support.")
                    st.exception(e)


def customer_service_dashboard() -> None:
    """Tableau de bord professionnel du service client pour le suivi des réclamations"""
    
    st.markdown("### Tableau de Bord Service Client")
    st.markdown("Suivez et gérez les demandes de service client.")
    
    # Customer ID input
    customer_id = st.text_input(
        "Identifiant Client",
        placeholder="Saisissez l'identifiant client pour voir l'historique des services",
        help="Saisissez l'identifiant client pour accéder à l'historique de ses demandes de service"
    )
    
    if customer_id:
        df = load_data()
        if not df.empty:
            customer_claims = df[df['customer_id'] == customer_id].sort_values('timestamp', ascending=False)
            
            if not customer_claims.empty:
                st.markdown(f"#### Historique des Demandes de Service ({len(customer_claims)} demandes)")
                
                # Summary metrics
                col1, col2, col3, col4 = st.columns(4)
                with col1:
                    st.metric("Total des Demandes", len(customer_claims))
                with col2:
                    late_count = customer_claims['is_late_delivery'].sum()
                    st.metric("Problèmes de Livraison", late_count)
                with col3:
                    categories = customer_claims['category'].value_counts()
                    st.metric("Plus Fréquent", categories.index[0] if not categories.empty else "N/A")
                with col4:
                    recent = customer_claims.iloc[0]['timestamp'] if len(customer_claims) > 0 else "N/A"
                    st.metric("Dernière Demande", recent[:10] if isinstance(recent, str) else recent.strftime('%Y-%m-%d'))
                
                # Detailed view
                for idx, claim in customer_claims.iterrows():
                    # Convert timestamp to string for display
                    timestamp_str = str(claim['timestamp'])[:10] if isinstance(claim['timestamp'], str) else claim['timestamp'].strftime('%Y-%m-%d')
                    with st.expander(f"Demande #{len(customer_claims) - idx} - {claim['category']} | {timestamp_str}"):
                        col_a, col_b = st.columns([1, 2])
                        
                        with col_a:
                            st.markdown("**Détails de la Demande**")
                            st.write(f"**Commande:** {claim['order_id']}")
                            # Convert timestamp to string for display
                            timestamp_display = str(claim['timestamp'])[:19] if isinstance(claim['timestamp'], str) else claim['timestamp'].strftime('%Y-%m-%d %H:%M:%S')
                            st.write(f"**Date:** {timestamp_display}")
                            st.write(f"**Catégorie:** {claim['category']}")
                            st.write(f"**Statut SLA:** {claim.get('sla_status', 'Inconnu')}")
                            
                            if claim['is_late_delivery']:
                                st.markdown("**Priorité:** Élevée")
                        
                        with col_b:
                            st.markdown("**Demande du Client**")
                            st.write(claim['claim_text'])
                            
                            st.markdown("**Réponse du Service**")
                            st.success(claim.get('response_title', 'Réponse'))
                            st.info(claim.get('response_body', 'Aucune réponse disponible'))
            else:
                st.info("Aucune demande de service trouvée pour cet identifiant client.")
        else:
            st.info("Aucune demande de service dans le système.")
    else:
        st.info("Veuillez saisir un identifiant client pour voir l'historique de ses demandes de service.")


def administrative_console() -> None:
    """Console administrative professionnelle pour la gestion du système"""
    
    # Authentication
    with st.sidebar:
        st.markdown("### Accès Système")
        admin_password = st.text_input(
            "Mot de Passe Administratif",
            type="password",
            help="Saisissez les identifiants administratifs"
        )
    
    if admin_password == ADMIN_PASSWORD:
        st.markdown("### Console Administrative")
        st.markdown("Gestion et analyse des demandes de service à l'échelle du système.")
        
        # Load data
        df = load_data()
        print(f"DEBUG - Admin console: DataFrame shape: {df.shape}, empty: {df.empty}")
        if not df.empty:
            # Executive summary
            st.markdown("#### Résumé Exécutif")
            
            col1, col2, col3, col4, col5 = st.columns(5)
            with col1:
                st.metric("Total des Demandes", len(df))
            with col2:
                late_count = df['is_late_delivery'].sum()
                st.metric("Violations SLA", late_count)
            with col3:
                breach_rate = (late_count / len(df)) * 100 if len(df) > 0 else 0
                st.metric("Taux de Violation", f"{breach_rate:.1f}%")
            with col4:
                # Convert timestamp to string for filtering
                today_date = datetime.now().strftime('%Y-%m-%d')
                today_count = len(df[df['timestamp'].astype(str).str.contains(today_date)])
                st.metric("Volume Aujourd'hui", today_count)
            with col5:
                categories = df['category'].value_counts()
                st.metric("Catégorie Principale", categories.index[0] if not categories.empty else "N/A")
            
            # Advanced filtering
            st.markdown("#### Analyse des Données")
            
            filter_col1, filter_col2, filter_col3 = st.columns(3)
            
            with filter_col1:
                category_filter = st.selectbox(
                    "Filtre par Catégorie",
                    ["Toutes les Catégories"] + list(df['category'].unique()),
                    help="Filtrer par catégorie de demande"
                )
            
            with filter_col2:
                sla_filter = st.selectbox(
                    "Statut SLA",
                    ["Toutes les Demandes", "SLA Violé", "Dans les Délais SLA"],
                    help="Filtrer par conformité SLA"
                )
            
            with filter_col3:
                date_range = st.date_input(
                    "Plage de Dates",
                    value=[datetime.now().date()],
                    help="Filtrer par plage de dates"
                )
            
            # Apply filters
            filtered_df = df.copy()
            
            if category_filter != "Toutes les Catégories":
                filtered_df = filtered_df[filtered_df['category'] == category_filter]
            
            if sla_filter == "SLA Violé":
                filtered_df = filtered_df[filtered_df['is_late_delivery'] == True]
            elif sla_filter == "Dans les Délais SLA":
                filtered_df = filtered_df[filtered_df['is_late_delivery'] == False]
            
            # Professional data display
            if not filtered_df.empty:
                st.markdown(f"#### Résultats Filtrés ({len(filtered_df)} demandes)")
                
                # Prepare display data
                display_df = filtered_df[['timestamp', 'order_id', 'customer_id', 'category', 'response_title', 'is_late_delivery', 'sla_status']].copy()
                display_df.columns = ['Horodatage', 'ID Commande', 'ID Client', 'Catégorie', 'Réponse', 'Violation SLA', 'Statut SLA']
                display_df['Horodatage'] = pd.to_datetime(display_df['Horodatage']).dt.strftime('%Y-%m-%d %H:%M')
                display_df['Violation SLA'] = display_df['Violation SLA'].map({True: 'Oui', False: 'Non'})
                
                # Color coding for SLA breaches
                def highlight_sla_breach(row):
                    if row['Violation SLA'] == 'Oui':
                        return ['background-color: #ffebee'] * len(row)
                    return [''] * len(row)
                
                st.dataframe(
                    display_df.style.apply(highlight_sla_breach, axis=1),
                    use_container_width=True,
                    height=400
                )
                
                # Export functionality
                col_export1, col_export2 = st.columns(2)
                
                with col_export1:
                    csv_data = filtered_df.to_csv(index=False)
                    st.download_button(
                        label="Exporter les Données Filtrées",
                        data=csv_data,
                        file_name=f"demandes_service_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv",
                        mime="text/csv"
                    )
                
                with col_export2:
                    if st.button("Générer Rapport Exécutif"):
                        st.info("La fonctionnalité de génération de rapport exécutif serait implémentée ici.")
                
                # Analytics
                st.markdown("#### Analytics de Performance")
                
                col_analytics1, col_analytics2 = st.columns(2)
                
                with col_analytics1:
                    st.markdown("**Distribution par Catégorie**")
                    category_counts = filtered_df['category'].value_counts()
                    st.bar_chart(category_counts)
                
                with col_analytics2:
                    st.markdown("**Conformité SLA**")
                    sla_counts = filtered_df['is_late_delivery'].value_counts()
                    sla_labels = ['Dans les Délais SLA' if not x else 'SLA Violé' for x in sla_counts.index]
                    
                    # Create pie chart data
                    import plotly.express as px
                    fig = px.pie(values=sla_counts.values, names=sla_labels, 
                               title="Distribution des Violations SLA")
                    st.plotly_chart(fig, use_container_width=True)
                
            else:
                st.info("Aucune demande ne correspond aux critères sélectionnés.")
        else:
            st.info("Aucune demande de service dans le système.")
            
    else:
        st.warning("Accès refusé. Veuillez saisir des identifiants administratifs valides.")
        st.info("Cette console fournit des analyses et des capacités de gestion à l'échelle du système.")



if __name__ == "__main__":
    main()


