from rest_framework import viewsets, status
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from django.shortcuts import get_object_or_404
from .models import Reminder, DoseSchedule
from .serializers import ReminderSerializer, ReminderListSerializer


class ReminderViewSet(viewsets.ModelViewSet):
    """ViewSet for managing reminders"""
    permission_classes = [IsAuthenticated]
    
    def get_queryset(self):
        """Return reminders for current user only"""
        return Reminder.objects.filter(user=self.request.user).prefetch_related('dose_schedules')
    
    def get_serializer_class(self):
        """Use different serializers for list and detail views"""
        if self.action == 'list':
            return ReminderListSerializer
        return ReminderSerializer
    
    def list(self, request, *args, **kwargs):
        """List all reminders for current user"""
        queryset = self.get_queryset()
        
        # Optional filtering
        is_active = request.query_params.get('is_active')
        if is_active is not None:
            is_active_bool = is_active.lower() == 'true'
            queryset = queryset.filter(is_active=is_active_bool)
        
        medicine_type = request.query_params.get('medicine_type')
        if medicine_type:
            queryset = queryset.filter(medicine_type=medicine_type)
        
        serializer = self.get_serializer(queryset, many=True)
        return Response({
            'count': queryset.count(),
            'results': serializer.data
        }, status=status.HTTP_200_OK)
    
    def create(self, request, *args, **kwargs):
        """Create new reminder with dose schedules"""
        serializer = self.get_serializer(data=request.data, context={'request': request})
        if serializer.is_valid():
            reminder = serializer.save()
            return Response({
                'message': 'Reminder created successfully',
                'data': ReminderSerializer(reminder).data
            }, status=status.HTTP_201_CREATED)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
    
    def retrieve(self, request, *args, **kwargs):
        """Get single reminder details"""
        instance = self.get_object()
        serializer = self.get_serializer(instance)
        return Response(serializer.data, status=status.HTTP_200_OK)
    
    def update(self, request, *args, **kwargs):
        """Update reminder (full update)"""
        partial = kwargs.pop('partial', False)
        instance = self.get_object()
        serializer = self.get_serializer(instance, data=request.data, partial=partial, context={'request': request})
        if serializer.is_valid():
            reminder = serializer.save()
            return Response({
                'message': 'Reminder updated successfully',
                'data': ReminderSerializer(reminder).data
            }, status=status.HTTP_200_OK)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
    
    def partial_update(self, request, *args, **kwargs):
        """Partial update reminder"""
        kwargs['partial'] = True
        return self.update(request, *args, **kwargs)
    
    def destroy(self, request, *args, **kwargs):
        """Delete reminder"""
        instance = self.get_object()
        
        # Also delete linked inventory if exists
        if hasattr(instance, 'inventory_items'):
            instance.inventory_items.all().delete()
        
        instance.delete()
        return Response({
            'message': 'Reminder deleted successfully'
        }, status=status.HTTP_204_NO_CONTENT)
    
    @action(detail=True, methods=['post'])
    def deactivate(self, request, pk=None):
        """Deactivate a reminder without deleting"""
        reminder = self.get_object()
        reminder.is_active = False
        reminder.save()
        
        return Response({
            'message': 'Reminder deactivated successfully',
            'data': ReminderSerializer(reminder).data
        }, status=status.HTTP_200_OK)
    
    @action(detail=True, methods=['post'])
    def activate(self, request, pk=None):
        """Activate a reminder"""
        reminder = self.get_object()
        
        # Check if quantity is available
        if reminder.quantity <= 0:
            return Response({
                'error': 'Cannot activate reminder with zero quantity. Please update quantity first.'
            }, status=status.HTTP_400_BAD_REQUEST)
        
        reminder.is_active = True
        reminder.save()
        
        return Response({
            'message': 'Reminder activated successfully',
            'data': ReminderSerializer(reminder).data
        }, status=status.HTTP_200_OK)
    
    @action(detail=True, methods=['post'])
    def update_quantity(self, request, pk=None):
        """Update reminder quantity manually (e.g., after refill)"""
        reminder = self.get_object()
        new_quantity = request.data.get('quantity')
        
        if new_quantity is None:
            return Response({
                'error': 'Quantity is required'
            }, status=status.HTTP_400_BAD_REQUEST)
        
        try:
            new_quantity = float(new_quantity)
            if new_quantity < 0:
                return Response({
                    'error': 'Quantity cannot be negative'
                }, status=status.HTTP_400_BAD_REQUEST)
        except (ValueError, TypeError):
            return Response({
                'error': 'Invalid quantity value'
            }, status=status.HTTP_400_BAD_REQUEST)
        
        # Update reminder quantity
        old_quantity = reminder.quantity
        reminder.quantity = new_quantity
        reminder.save()
        
        # Update linked inventory
        if hasattr(reminder, 'inventory_items') and reminder.inventory_items.exists():
            inventory = reminder.inventory_items.first()
            inventory.current_quantity = new_quantity
            inventory.save()
        
        return Response({
            'message': 'Quantity updated successfully',
            'old_quantity': old_quantity,
            'new_quantity': new_quantity,
            'data': ReminderSerializer(reminder).data
        }, status=status.HTTP_200_OK)
    
    @action(detail=False, methods=['get'])
    def today_schedule(self, request):
        """Get today's dose schedule"""
        from django.utils import timezone
        
        reminders = self.get_queryset().filter(is_active=True)
        today_doses = []
        
        for reminder in reminders:
            for dose in reminder.dose_schedules.all():
                today_doses.append({
                    'reminder_id': reminder.id,
                    'medicine_name': reminder.medicine_name,
                    'dose_number': dose.dose_number,
                    'amount': dose.amount,
                    'time': dose.time,
                    'medicine_type': reminder.medicine_type
                })
        
        # Sort by time
        today_doses.sort(key=lambda x: x['time'])
        
        return Response({
            'date': timezone.now().date(),
            'total_doses': len(today_doses),
            'doses': today_doses
        }, status=status.HTTP_200_OK)